"""
Fase 3 · Análisis de ambigüedad (ISO/IEC/IEEE 29148).

Aplica las reglas léxicas activas del catálogo a cada enunciado. Las reglas
llegan como objetos simples (`Regla`) para que este módulo no dependa de la
base de datos.

Dos clases de regla:
  - De términos: el patrón es una lista separada por comas
    ("rápido, fácil, amigable"); se busca cada término en el enunciado.
  - De multiplicidad: se usa el análisis gramatical de la fase 1 (verbos
    coordinados con "y"), porque no se puede expresar como lista de términos.
"""

import re
from dataclasses import dataclass

MULTIPLICIDAD = 'Multiplicidad'

SEVERIDAD_POR_TIPO = {
    'Ambigüedad': 'alta',
    'No verificable': 'alta',
    'Incompletitud': 'media',
    MULTIPLICIDAD: 'baja',
}


@dataclass
class Regla:
    codigo: str
    tipo_defecto: str
    patron: str
    accion_sugerida: str


@dataclass
class Hallazgo:
    regla: Regla
    termino: str
    detalle: str
    severidad: str


def terminos(patron):
    return [t.strip() for t in patron.split(',') if t.strip()]


def _expresion(termino):
    """
    Busca el término como palabra completa. Si termina en letra admite el
    plural (mucho -> muchos, fácil -> fáciles), pero no otras palabras que
    empiecen igual (poco no coincide con "pocotón").
    """
    final = r'(?:s|es)?(?!\w)' if termino[-1].isalpha() else ''
    return re.compile(r'(?<!\w)' + re.escape(termino) + final, re.IGNORECASE)


def detectar(texto, verbos_coordinados, reglas):
    """Devuelve la lista de Hallazgo del enunciado."""
    hallazgos = []
    for regla in reglas:
        severidad = SEVERIDAD_POR_TIPO.get(regla.tipo_defecto, 'media')
        if regla.tipo_defecto == MULTIPLICIDAD:
            if verbos_coordinados:
                hallazgos.append(Hallazgo(
                    regla, ' y '.join(verbos_coordinados),
                    f'El enunciado combina varias acciones ({", ".join(verbos_coordinados)}). '
                    f'{regla.accion_sugerida}.', severidad))
            continue
        for termino in terminos(regla.patron):
            encontrado = _expresion(termino).search(texto)
            if encontrado:
                hallazgos.append(Hallazgo(
                    regla, encontrado.group(0),
                    f'«{encontrado.group(0)}» es un término de {regla.tipo_defecto.lower()}. '
                    f'{regla.accion_sugerida}.', severidad))
    return hallazgos
