"""
Fases 2 y 4 con Claude (API de Anthropic).

Mismo contrato que las versiones simuladas, pero por LOTES (una sola llamada
para todos los enunciados de una ejecución):

    clasificar_lote(textos, ...)  -> [clasificador.Clasificacion]   (fase 2)
    proponer_lote(items, ...)     -> [ears.Propuesta]               (fase 4)

La respuesta se pide con "salida estructurada" (un esquema JSON): Claude solo
puede devolver categorías y patrones que existen en los catálogos, y el
resultado siempre es JSON válido.

Credenciales: cada modelo del catálogo puede tener su propia clave (guardada
cifrada en Catálogos → Modelos). Si no tiene, el SDK usa ANTHROPIC_API_KEY (o
ANTHROPIC_AUTH_TOKEN) del entorno; settings.py ya carga el archivo .env.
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


FALTA_CLAVE = ('Falta la clave de la API de Anthropic: guárdala en Catálogos → Modelos de lenguaje '
               '(o agrega ANTHROPIC_API_KEY al archivo .env).')


def disponible(clave=''):
    """¿Hay credenciales? `clave` es la del modelo; si no hay, se mira el .env. No las valida."""
    return bool(clave or os.getenv('ANTHROPIC_API_KEY') or os.getenv('ANTHROPIC_AUTH_TOKEN'))


@lru_cache(maxsize=8)
def _cliente(clave=''):
    """Un cliente por clave. Sin clave propia, el SDK toma la del entorno."""
    return anthropic.Anthropic(api_key=clave or None, max_retries=3)


def mensaje_de_error(error, modelo):
    """Traduce un error de la API de Anthropic a un mensaje apto para mostrar en pantalla."""
    if isinstance(error, anthropic.AuthenticationError):
        return ('La clave de la API de Anthropic no es válida. Revísala en Catálogos → Modelos de lenguaje '
                '(o ANTHROPIC_API_KEY en el archivo .env).')
    if isinstance(error, anthropic.PermissionDeniedError):
        return 'La clave de la API no tiene permiso para usar este modelo.'
    if isinstance(error, anthropic.NotFoundError):
        return f'El modelo «{modelo}» no existe. Corrige el identificador en Catálogos.'
    if isinstance(error, anthropic.RateLimitError):
        return 'Se alcanzó el límite de uso de la API de Anthropic. Intenta de nuevo en unos minutos.'
    if isinstance(error, anthropic.APIStatusError):
        return f'La API de Anthropic respondió con un error ({error.status_code}).'
    if isinstance(error, anthropic.APIConnectionError):
        return 'No se pudo conectar con la API de Anthropic. Revisa la conexión a internet.'
    return 'Error inesperado al usar la API de Anthropic.'


def _pedir_json(modelo, sistema, contenido, esquema, esfuerzo, max_tokens=16000, clave=''):
    """Una llamada a Claude que devuelve un objeto JSON conforme a `esquema`."""
    if not disponible(clave):
        raise ErrorClaude(FALTA_CLAVE)
    try:
        respuesta = _cliente(clave).beta.messages.create(
            model=modelo,
            max_tokens=max_tokens,
            betas=[BETA_FALLBACK],
            fallbacks='default',
            cache_control={'type': 'ephemeral'},  # el sistema (con los catálogos) se reutiliza entre llamadas
            system=sistema,
            messages=[{'role': 'user', 'content': contenido}],
            output_config={'effort': esfuerzo, 'format': {'type': 'json_schema', 'schema': esquema}},
        )
    except anthropic.APIError as error:
        raise ErrorClaude(mensaje_de_error(error, modelo)) from error

    if respuesta.stop_reason == 'refusal':
        raise ErrorClaude('Claude no procesó el texto (rechazo de seguridad). Usa el modelo simulado para este texto.')
    if respuesta.stop_reason == 'max_tokens':
        raise ErrorClaude('La respuesta de Claude quedó incompleta. Procesa menos textos a la vez.')
    texto = next((b.text for b in respuesta.content if b.type == 'text'), '')
    try:
        return json.loads(texto)
    except json.JSONDecodeError:
        raise ErrorClaude('Claude devolvió una respuesta que no es JSON válido.')


# Para otros módulos (p. ej. la memoria del asistente)
pedir_json = _pedir_json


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


def clasificar_lote(textos, modelo=MODELO_POR_DEFECTO, taxonomia=None, clave=''):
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
    datos = _pedir_json(modelo, sistema, contenido, esquema, esfuerzo='low', clave=clave)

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
   original dice otra cosa.
7. Si se indican "Defectos detectados" (los encontraron las reglas léxicas del catálogo, según ISO/IEC/IEEE
   29148), resuélvelos todos aplicando su acción sugerida: el término señalado NO debe aparecer en el
   enunciado (reemplázalo por un criterio verificable o por un [marcador], según la regla 4). En
   "Multiplicidad" no puedes dividir el requisito: conserva todas las acciones y el analista decidirá si lo
   divide."""


def proponer_lote(items, modelo=MODELO_POR_DEFECTO, patrones=None, clave=''):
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
            + (f'\n    Defectos detectados: ' + '; '.join(
                f'«{termino}» ({tipo}: {accion})' for tipo, termino, accion in d.defectos) if d.defectos else '')
            + (f'\n    Patrón obligatorio: {patron}' if patron else ''))
    contenido = 'Escribe la sugerencia EARS de cada requisito (usa el mismo índice):\n\n' + '\n\n'.join(bloques)
    datos = _pedir_json(modelo, sistema, contenido, esquema, esfuerzo='medium', clave=clave)

    resultado = []
    for (_, patron), r in zip(items, _por_indice(datos['propuestas'], len(items), 'sugerencia')):
        resultado.append(ears.Propuesta(patron or r['patron'], ' '.join(r['texto'].split())))
    return resultado


# --------------------------------------------------------------- Criterios de aceptación

SISTEMA_CRITERIOS = """Eres un analista de QA experto en ISO/IEC/IEEE 29148. Escribes criterios de aceptación
Given-When-Then en español para un requisito ya validado (enunciado EARS).

Reglas:
1. Propón entre 2 y 3 criterios: el caso principal y casos alternativos o de error que el requisito implique
   (por ejemplo, el dato no existe, se superó un límite, el usuario no tiene permiso). No inventes funciones
   que el requisito no menciona.
2. Cada criterio debe ser verificable por un tester: un resultado observable, no una intención.
3. "dado" es el contexto previo, "cuando" la acción o evento, "entonces" el resultado esperado. Escribe cada
   parte en minúscula inicial, sin las palabras "Dado", "Cuando" ni "Entonces" y sin punto final.
4. NO inventes cifras, umbrales ni datos que el requisito no da: usa un marcador entre corchetes para que el
   analista lo complete, por ejemplo "[N] segundos", "[mensaje de error]".
5. Para requisitos no funcionales, describe la prueba que mide la cualidad (condiciones, medición y umbral).
6. No repitas los criterios que el requisito ya tiene."""


def proponer_criterios(enunciado, datos, existentes=(), modelo=MODELO_POR_DEFECTO, clave=''):
    """
    Propone criterios Given-When-Then para un requisito. `datos` es un
    ears.DatosRequisito; `existentes` son (dado, cuando, entonces) ya guardados.
    """
    from .organizacion import Criterio  # import local: organizacion no depende de Claude

    esquema = {
        'type': 'object',
        'properties': {'criterios': {'type': 'array', 'items': {
            'type': 'object',
            'properties': {'dado': {'type': 'string'}, 'cuando': {'type': 'string'}, 'entonces': {'type': 'string'}},
            'required': ['dado', 'cuando', 'entonces'],
            'additionalProperties': False,
        }}},
        'required': ['criterios'],
        'additionalProperties': False,
    }
    contenido = (
        f'Requisito: {enunciado}\n'
        f'Texto original del interesado: «{datos.texto_origen or "(no disponible)"}»\n'
        f'Tipo: {datos.tipo} · ISO 25010: {datos.subcaracteristica or "—"} · Actor: {datos.actor or "—"}')
    if existentes:
        contenido += '\n\nCriterios que ya tiene (no los repitas):\n' + '\n'.join(
            f'- Dado {d}, cuando {c}, entonces {e}' for d, c, e in existentes)
    datos_json = _pedir_json(modelo, SISTEMA_CRITERIOS, contenido, esquema, esfuerzo='medium', max_tokens=4000,
                             clave=clave)
    limpiar = lambda t: ' '.join(t.split()).rstrip('.')
    return [Criterio(limpiar(c['dado']), limpiar(c['cuando']), limpiar(c['entonces']))
            for c in datos_json['criterios'] if c['dado'].strip() and c['cuando'].strip() and c['entonces'].strip()][:3]


# --------------------------------------------------------------- Módulo y prioridad

SISTEMA_ORGANIZACION = """Eres un analista de requisitos de software. Para un requisito ya validado propones:
- modulo: el módulo funcional del sistema al que pertenece. Si alguno de los módulos existentes del proyecto
  encaja, usa ese nombre EXACTO; si no, crea uno breve en español (2 a 4 palabras, por ejemplo
  "Gestión de reservas", "Pagos", "Notificaciones"). Los no funcionales se agrupan por su cualidad
  ("Rendimiento", "Seguridad", "Usabilidad", "Disponibilidad y continuidad").
- prioridad MoSCoW: "must" (imprescindible para que el sistema cumpla su objetivo), "should" (importante pero
  no bloqueante), "could" (deseable) o "wont" (fuera de esta versión). Básate en cómo lo expresó el interesado
  ("tiene que", "debería", "sería bueno", "más adelante") y en su peso para el negocio.
- justificacion: una frase breve en español que cite la expresión o la razón que motivó la prioridad.

Además propones los atributos de ISO/IEC/IEEE 29148 (5.2.8), cada uno con un motivo de una frase en español:
- razon: por qué existe el requisito, qué necesidad del interesado o problema resuelve (1 o 2 frases, sin repetir
  el enunciado). Es la justificación del requisito, distinta de la de su prioridad.
- riesgo: "alto", "medio" o "bajo": qué tan grave sería que el requisito falle o no se cumpla (datos personales
  o de salud, dinero, seguridad o disponibilidad del servicio pesan más que reportes o comodidades).
- dificultad: "alta", "media" o "baja": esfuerzo técnico de construirlo (integraciones con otros sistemas,
  tiempo real, video o cálculos complejos son más difíciles que un formulario o una consulta).
- dependencias: códigos de los OTROS requisitos del proyecto que deben existir antes para que este funcione
  (p. ej. pagar una cita depende de poder reservarla). Elige solo de la lista que se te da, y solo si la
  dependencia es clara; si no hay ninguna, devuelve una lista vacía."""

# Cuántos requisitos del proyecto se le pasan como candidatos a dependencia (y cuánto de cada enunciado)
MAX_CANDIDATOS_DEPENDENCIA = 80
LARGO_CANDIDATO = 180


def proponer_organizacion(enunciado, datos, modulos_existentes=(), modelo=MODELO_POR_DEFECTO, clave='',
                          otros_requisitos=()):
    """
    Módulo, prioridad MoSCoW y atributos de ISO 29148 para un requisito. `otros_requisitos` son
    [(codigo, enunciado)] del proyecto, candidatos a dependencia. Devuelve un dict con modulo, prioridad,
    justificacion (de la prioridad), razon, riesgo, dificultad y dependencias (códigos), cada atributo
    con su motivo.
    """
    con_motivo = lambda valor: {  # noqa: E731
        'type': 'object', 'properties': {'valor': valor, 'motivo': {'type': 'string'}},
        'required': ['valor', 'motivo'], 'additionalProperties': False}
    esquema = {
        'type': 'object',
        'properties': {
            'modulo': {'type': 'string'},
            'prioridad': {'type': 'string', 'enum': ['must', 'should', 'could', 'wont']},
            'justificacion': {'type': 'string'},
            'razon': {'type': 'string'},
            'riesgo': con_motivo({'type': 'string', 'enum': ['alto', 'medio', 'bajo']}),
            'dificultad': con_motivo({'type': 'string', 'enum': ['alta', 'media', 'baja']}),
            'dependencias': con_motivo({'type': 'array', 'items': {'type': 'string'}}),
        },
        'required': ['modulo', 'prioridad', 'justificacion', 'razon', 'riesgo', 'dificultad', 'dependencias'],
        'additionalProperties': False,
    }
    candidatos = list(otros_requisitos)[:MAX_CANDIDATOS_DEPENDENCIA]
    lista = '\n'.join(f'- {codigo}: {" ".join(texto.split())[:LARGO_CANDIDATO]}' for codigo, texto in candidatos)
    contenido = (
        f'Requisito: {enunciado}\n'
        f'Texto original del interesado: «{datos.texto_origen or "(no disponible)"}»\n'
        f'Tipo: {datos.tipo} · ISO 25010: {datos.subcaracteristica or "—"} · Actor: {datos.actor or "—"}\n'
        f'Módulos existentes del proyecto: {", ".join(modulos_existentes) or "(ninguno todavía)"}\n\n'
        f'Otros requisitos del proyecto (candidatos a dependencia):\n{lista or "(no hay otros requisitos)"}')
    r = _pedir_json(modelo, SISTEMA_ORGANIZACION, contenido, esquema, esfuerzo='low', max_tokens=3000, clave=clave)
    limpio = lambda t: ' '.join((t or '').split())  # noqa: E731
    modulo = limpio(r['modulo']).rstrip('.')[:80]
    # Si coincide con uno existente salvo mayúsculas, se usa el existente (no se duplica el módulo)
    modulo = next((m for m in modulos_existentes if m.lower() == modulo.lower()), modulo)
    # Solo códigos que existen en la lista (la IA podría inventar uno), sin repetir
    validos = {codigo.upper(): codigo for codigo, _ in candidatos}
    dependencias = list(dict.fromkeys(validos[c.strip().upper()] for c in r['dependencias']['valor']
                                      if c.strip().upper() in validos))
    return {
        'modulo': modulo, 'prioridad': r['prioridad'], 'justificacion': limpio(r['justificacion']),
        'razon': limpio(r['razon']),
        'riesgo': r['riesgo']['valor'], 'motivo_riesgo': limpio(r['riesgo']['motivo']),
        'dificultad': r['dificultad']['valor'], 'motivo_dificultad': limpio(r['dificultad']['motivo']),
        'dependencias': dependencias, 'motivo_dependencias': limpio(r['dependencias']['motivo']),
    }


# --------------------------------------------------------------- Valores para [marcadores]

SISTEMA_VALORES = """Eres un analista de requisitos de software. Un requisito tiene [marcadores] que el
interesado todavía no definió. Para cada marcador propones un valor de referencia razonable para el dominio
del sistema, que el analista confirmará con el cliente.

Reglas:
1. El valor REEMPLAZA al marcador completo, corchetes incluidos: escribe solo lo que va en su lugar y que la
   frase quede bien escrita en español. Si después del marcador ya dice "segundos" o "%", da solo el número.
2. Valores concretos y verificables (números, nombres de roles, mensajes, condiciones), sin rangos ni "aprox.".
3. Si el texto original del interesado da una pista, úsala. Si no, usa referencias habituales de la industria
   para ese tipo de sistema.
4. motivo: una frase breve en español que explique de dónde sale el valor (pista del texto, estándar o práctica
   común), para que el analista pueda defenderlo ante el cliente."""


def proponer_valores(enunciado, datos, items, modelo=MODELO_POR_DEFECTO, sistema='', clave=''):
    """
    Un valor por marcador. `items` = [(etiqueta, marcador, texto donde aparece)].
    Devuelve [(valor, motivo)] en el mismo orden.
    """
    if not items:
        return []
    esquema = {
        'type': 'object',
        'properties': {'valores': {'type': 'array', 'items': {
            'type': 'object',
            'properties': {'indice': {'type': 'integer'}, 'valor': {'type': 'string'}, 'motivo': {'type': 'string'}},
            'required': ['indice', 'valor', 'motivo'],
            'additionalProperties': False,
        }}},
        'required': ['valores'],
        'additionalProperties': False,
    }
    contenido = (
        f'Sistema: {sistema or "(no indicado)"}\n'
        f'Requisito: {enunciado}\n'
        f'Texto original del interesado: «{datos.texto_origen or "(no disponible)"}»\n'
        f'Tipo: {datos.tipo} · ISO 25010: {datos.subcaracteristica or "—"} · Actor: {datos.actor or "—"}\n\n'
        'Propón un valor para cada marcador (usa el mismo índice):\n' + '\n'.join(
            f'[{i}] {marcador} en {etiqueta}: «{texto}»' for i, (etiqueta, marcador, texto) in enumerate(items)))
    datos_json = _pedir_json(modelo, SISTEMA_VALORES, contenido, esquema, esfuerzo='medium', max_tokens=4000,
                             clave=clave)
    return [(' '.join(r['valor'].split()), ' '.join(r['motivo'].split()))
            for r in _por_indice(datos_json['valores'], len(items), 'valor')]
