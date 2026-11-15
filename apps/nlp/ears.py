"""
Fase 4 · Normalización EARS (generador SIMULADO).

Arma la sugerencia a partir de lo extraído en las fases 1-2:

  1. Patrón: según cómo empieza la condición (cuando -> evento, si -> no
     deseado, mientras -> estado); sin condición, Ubicuo.
  2. Cuerpo: "permitir al <actor> <acción> <objeto>" para funcionales; para
     no funcionales, una plantilla medible según la subcaracterística ISO 25010.
  3. Los datos que el texto no trae (umbrales, mecanismos) quedan como
     [marcadores] que el analista debe completar: el sistema no inventa cifras.

Un generador con LLM solo tendría que devolver la misma `Propuesta`.
"""

import re
from dataclasses import dataclass

UBICUO = 'Ubicuo'
EVENTO = 'Dirigido por evento'
ESTADO = 'Dirigido por estado'
NO_DESEADO = 'No deseado'
OPCIONAL = 'Opcional'
COMPLEJO = 'Complejo'

# Para qué sirve cada patrón, en palabras sencillas (ayuda «?» de la pantalla del requisito)
USO_PATRON = {
    UBICUO: 'Algo que el sistema debe cumplir siempre, sin ninguna condición.',
    EVENTO: 'El sistema reacciona a algo que ocurre (un disparador). Empieza con «Cuando».',
    ESTADO: 'Se cumple mientras el sistema permanece en una situación. Empieza con «Mientras».',
    NO_DESEADO: 'Qué hacer ante un error, un fallo o algo que no debería pasar. Empieza con «Si…, entonces».',
    OPCIONAL: 'Solo aplica si el sistema incluye cierta característica o módulo. Empieza con «Donde».',
    COMPLEJO: 'Combina una situación y un evento a la vez: «Mientras…, cuando…».',
}

PATRON_POR_CONECTOR = {
    'cuando': EVENTO, 'una vez que': EVENTO, 'antes de que': EVENTO, 'después de que': EVENTO,
    'si': NO_DESEADO, 'en caso de que': NO_DESEADO,
    'mientras': ESTADO, 'siempre que': ESTADO,
}
CONECTOR = re.compile(r'^(' + '|'.join(sorted(PATRON_POR_CONECTOR, key=len, reverse=True)) + r')\s+',
                      re.IGNORECASE)

# Acciones que realiza el propio sistema. Cualquier otra, si el actor es el
# Sistema, se entiende hecha por un usuario: "permitir al usuario consultar...".
VERBOS_DEL_SISTEMA = {'enviar', 'notificar', 'generar', 'calcular', 'validar', 'almacenar', 'guardar',
                      'mostrar', 'actualizar', 'bloquear', 'sincronizar', 'cifrar', 'responder',
                      'asignar', 'demorar', 'marcar', 'cancelar', 'recordar', 'emitir', 'procesar'}

# Verbos coloquiales -> verbo de especificación
VERBOS_NORMALIZADOS = {
    'sacar': 'registrar', 'llegar': 'enviar', 'ver': 'consultar', 'mirar': 'consultar',
    'poner': 'registrar', 'hacer': 'realizar', 'meter': 'ingresar', 'cambiar': 'modificar',
    'quitar': 'eliminar', 'borrar': 'eliminar', 'avisar': 'notificar', 'mandar': 'enviar',
}

PLANTILLAS_NO_FUNCIONALES = {
    'Comportamiento temporal': 'responder {a_la_consulta} en un tiempo máximo de [N] segundos para el [P] % de las solicitudes',
    'Capacidad': 'atender al menos [N] usuarios concurrentes sin superar el tiempo de respuesta definido',
    'Confidencialidad': 'cifrar {objeto_o_datos} y restringir su acceso a los usuarios autorizados mediante [mecanismo de control de acceso]',
    'Autenticidad': 'verificar la identidad de cada usuario mediante [mecanismo de autenticación] antes de permitir el acceso',
    'Responsabilidad': 'registrar en una bitácora el usuario, la fecha y la acción de cada [operación auditada]',
    'Operabilidad': 'permitir que un usuario nuevo complete [tarea principal] en un máximo de [N] pasos sin asistencia',
    'Accesibilidad': 'cumplir el nivel [AA] de las pautas WCAG 2.1',
    'Disponibilidad': 'estar disponible el [99,5] % del tiempo mensual, excluyendo los mantenimientos programados',
    'Recuperabilidad': 'realizar copias de seguridad cada [N] horas y restablecer el servicio en un máximo de [M] horas',
    'Tolerancia a fallos': 'seguir prestando [funciones críticas] cuando falle [componente]',
    'Interoperabilidad': 'intercambiar [datos] con [sistema externo] mediante [formato o API]',
    'Adaptabilidad': 'funcionar en [navegadores y dispositivos soportados]',
    'Instalabilidad': 'poder instalarse en [entorno] en un máximo de [N] minutos',
    'Modificabilidad': 'permitir modificar [componente] sin afectar a los demás módulos',
}


@dataclass
class DatosRequisito:
    tipo: str                 # 'funcional' / 'no_funcional'
    subcaracteristica: str
    actor: str
    accion: str
    objeto: str
    condicion: str
    sistema_es_sujeto: bool = False   # el texto original dice "el sistema <verbo>"
    texto_origen: str = ''            # frase del interesado (contexto para Claude)
    # Defectos sin resolver de la fase 3: ((tipo, término, acción sugerida), ...). Claude los recibe para corregirlos.
    defectos: tuple = ()


@dataclass
class Propuesta:
    patron: str
    texto: str


def con_articulo(sustantivo):
    """'cita' -> 'la cita', 'horarios' -> 'los horarios' (heurística por terminación)."""
    if not sustantivo:
        return ''
    primera = sustantivo.split()[0].lower()
    if primera in ('el', 'la', 'los', 'las', 'un', 'una', 'su', 'sus'):
        return sustantivo
    # Plurales femeninos: -as y los que vienen de -ión, -dad, -tud o -se (clases, reservaciones)
    if primera.endswith(('as', 'iones', 'dades', 'tudes', 'ses')):
        return f'las {sustantivo}'
    if primera.endswith(('os', 'es')):
        return f'los {sustantivo}'
    if primera.endswith(('a', 'ión', 'dad', 'tud', 'umbre')):
        return f'la {sustantivo}'
    return f'el {sustantivo}'


def _a_actor(actor):
    """
    'Paciente' -> 'al paciente', 'Enfermera' -> 'a la enfermera'. Los terminados
    en -ista o -ente no indican género: se usa el masculino genérico.
    """
    nombre = actor.lower()
    femenino = nombre.endswith('a') and not nombre.endswith('ista')
    return f'a la {nombre}' if femenino else f'al {nombre}'


def _sin_conector(condicion):
    texto = CONECTOR.sub('', condicion.strip()).rstrip(',.; ')
    return texto[:1].lower() + texto[1:]


def detectar_patron(condicion):
    m = CONECTOR.match(condicion.strip()) if condicion else None
    return PATRON_POR_CONECTOR[m.group(1).lower()] if m else UBICUO


def _cuerpo(d):
    objeto = con_articulo(d.objeto)
    if d.tipo == 'no_funcional':
        plantilla = PLANTILLAS_NO_FUNCIONALES.get(d.subcaracteristica)
        if plantilla:
            return plantilla.format(
                a_la_consulta=f'a la consulta de {objeto}' if objeto else 'a cada solicitud',
                objeto_o_datos=objeto or 'los datos personales')
        return f'{d.accion or "[acción]"} {objeto or "[objeto]"} cumpliendo [criterio medible]'
    verbo = VERBOS_NORMALIZADOS.get(d.accion, d.accion) or '[acción]'
    complemento = f'{verbo} {objeto or "[objeto]"}'
    if d.actor and d.actor.lower() != 'sistema':
        return f'permitir {_a_actor(d.actor)} {complemento}'
    if verbo in VERBOS_DEL_SISTEMA or verbo == '[acción]' or d.sistema_es_sujeto:
        return complemento
    return f'permitir al usuario {complemento}'


def proponer(datos: DatosRequisito, patron: str | None = None) -> Propuesta:
    """Genera la sugerencia EARS. Si no se indica `patron`, se deduce de la condición."""
    patron = patron or detectar_patron(datos.condicion)
    cuerpo = _cuerpo(datos)
    condicion = _sin_conector(datos.condicion) if datos.condicion else ''
    if patron == EVENTO:
        texto = f'Cuando {condicion or "[disparador]"}, el sistema deberá {cuerpo}.'
    elif patron == ESTADO:
        texto = f'Mientras {condicion or "[estado]"}, el sistema deberá {cuerpo}.'
    elif patron == NO_DESEADO:
        texto = f'Si {condicion or "[condición no deseada]"}, entonces el sistema deberá {cuerpo}.'
    elif patron == OPCIONAL:
        texto = f'Donde [característica incluida], el sistema deberá {cuerpo}.'
    elif patron == COMPLEJO:
        texto = f'Mientras [estado], cuando {condicion or "[disparador]"}, el sistema deberá {cuerpo}.'
    else:
        patron = UBICUO
        texto = f'El sistema deberá {cuerpo}.'
    return Propuesta(patron, re.sub(r'\s+', ' ', texto))


def tiene_marcadores(texto):
    """True si quedan [marcadores] sin completar."""
    return bool(re.search(r'\[[^\]]+\]', texto or ''))
