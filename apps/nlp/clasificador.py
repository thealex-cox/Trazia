"""
Fase 2 · Clasificación ISO/IEC 25010 (modelo SIMULADO).

Sustituye al modelo de lenguaje mientras no haya API key: busca raíces de
palabras asociadas a cada subcaracterística de calidad. Si encuentra alguna,
el requisito es NO FUNCIONAL; si no, es FUNCIONAL (Adecuación funcional).

Más adelante, un clasificador con LLM solo tiene que devolver el mismo
`Clasificacion` para reemplazar a este sin tocar el resto del pipeline.
"""

import re
from dataclasses import dataclass

FUNCIONAL = 'funcional'
NO_FUNCIONAL = 'no_funcional'

# (característica, subcaracterística) -> raíces que la delatan
INDICADORES = {
    ('Eficiencia de desempeño', 'Comportamiento temporal'):
        ['rápid', 'lent', 'demor', 'segundo', 'milisegundo', 'tiempo de respuesta', 'rendimiento', 'desempeño'],
    ('Eficiencia de desempeño', 'Capacidad'):
        ['concurrent', 'simultáne', 'capacidad para', 'soportar hasta'],
    ('Seguridad', 'Confidencialidad'):
        ['protegid', 'proteger', 'confidencial', 'privacidad', 'delicad', 'sensible', 'cifr', 'encript',
         'no autorizad'],
    ('Seguridad', 'Autenticidad'):
        ['autentic', 'contraseña', 'inicio de sesión', 'iniciar sesión', 'doble factor'],
    ('Seguridad', 'Responsabilidad'):
        ['auditor', 'bitácora', 'quién modificó'],
    ('Usabilidad', 'Operabilidad'):
        ['fácil de usar', 'fácil', 'intuitiv', 'amigable', 'sencill', 'usabilidad'],
    ('Usabilidad', 'Accesibilidad'):
        ['accesib', 'discapacidad', 'lector de pantalla'],
    ('Fiabilidad', 'Disponibilidad'):
        ['disponib', '24/7', 'siempre activo', 'caíd'],
    ('Fiabilidad', 'Recuperabilidad'):
        ['respaldo', 'copia de seguridad', 'recuperar la información'],
    ('Fiabilidad', 'Tolerancia a fallos'):
        ['tolerancia a fallos', 'aunque falle', 'si falla el servidor'],
    ('Compatibilidad', 'Interoperabilidad'):
        ['integrar con', 'integración con', 'interoper', 'compatible con', 'exportar a', 'importar desde'],
    ('Portabilidad', 'Adaptabilidad'):
        ['cualquier navegador', 'multiplataforma', 'android', 'ios', 'distintos dispositivos'],
    ('Portabilidad', 'Instalabilidad'):
        ['instalar', 'instalación'],
    ('Mantenibilidad', 'Modificabilidad'):
        ['mantenib', 'modificar fácilmente', 'modular'],
}

POR_DEFECTO = ('Adecuación funcional', 'Completitud funcional')


@dataclass
class Clasificacion:
    tipo: str                 # FUNCIONAL o NO_FUNCIONAL
    caracteristica: str
    subcaracteristica: str
    evidencias: list[str]     # palabras que motivaron la decisión


def clasificar(texto: str) -> Clasificacion:
    minusculas = texto.lower()
    mejor, evidencias_mejor = None, []
    for (caracteristica, sub), raices in INDICADORES.items():
        evidencias = [r for r in raices if re.search(r'(?<!\w)' + re.escape(r), minusculas)]
        if len(evidencias) > len(evidencias_mejor):
            mejor, evidencias_mejor = (caracteristica, sub), evidencias
    if mejor is None:
        return Clasificacion(FUNCIONAL, *POR_DEFECTO, [])
    return Clasificacion(NO_FUNCIONAL, *mejor, evidencias_mejor)
