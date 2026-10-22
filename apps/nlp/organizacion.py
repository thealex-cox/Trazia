"""
Fase 5 · Organización modular (reglas, sin base de datos).

  modulo_para()    agrupa el requisito por tema
  prioridad_para() deduce MoSCoW de cómo lo expresó el interesado
  criterio_para()  propone un criterio de aceptación Given-When-Then

Igual que en las fases anteriores, son propuestas: el analista puede
cambiarlas en el detalle del requisito.
"""

import re
from dataclasses import dataclass

from .ears import VERBOS_NORMALIZADOS, con_articulo

# --- Módulos ---

# Tema -> raíces que lo delatan (en acción, objeto o enunciado final)
MODULOS_POR_TEMA = {
    'Notificaciones': ['notific', 'correo', 'mensaje', 'sms', 'alerta', 'recordatorio', 'avis'],
    'Reportes': ['reporte', 'informe', 'estadística', 'indicador', 'dashboard'],
    'Gestión de usuarios': ['usuario', 'contraseña', 'sesión', 'perfil', 'rol', 'cuenta'],
    'Pagos': ['pago', 'pagar', 'factura', 'cobro', 'tarjeta'],
}

# Los no funcionales se agrupan por su característica de calidad
MODULOS_NO_FUNCIONALES = {
    'Eficiencia de desempeño': 'Rendimiento',
    'Seguridad': 'Seguridad',
    'Usabilidad': 'Usabilidad',
    'Fiabilidad': 'Disponibilidad y continuidad',
    'Compatibilidad': 'Integraciones',
    'Portabilidad': 'Plataforma',
    'Mantenibilidad': 'Mantenibilidad',
}


def plural(palabra):
    if palabra.endswith('s'):  # ya está en plural (médicos, horarios)
        return palabra
    if palabra.endswith('z'):
        return palabra[:-1] + 'ces'
    if palabra.endswith('ión'):
        return palabra[:-3] + 'iones'
    if palabra[-1] in 'aeiouáéó':
        return palabra + 's'
    return palabra + 'es'


def modulo_para(tipo, caracteristica, accion, objeto, enunciado=''):
    """
    Se decide por la acción y el objeto. El enunciado EARS no se usa: la propia
    plantilla dice "permitir al usuario" y lo mandaría todo a Gestión de usuarios.
    """
    if tipo == 'no_funcional':
        return MODULOS_NO_FUNCIONALES.get(caracteristica, 'Requisitos de calidad')
    texto = f'{accion} {objeto}'.lower()
    for modulo, raices in MODULOS_POR_TEMA.items():
        if any(re.search(r'(?<!\w)' + re.escape(r), texto) for r in raices):
            return modulo
    nucleo = objeto.split()[0].lower() if objeto else ''
    return f'Gestión de {plural(nucleo)}' if nucleo else 'General'


# --- MoSCoW ---

# Se revisa en este orden: lo más específico primero ("no por ahora" antes que "debe")
EXPRESIONES_PRIORIDAD = [
    ('wont', ['no por ahora', 'más adelante', 'en el futuro', 'en una segunda fase', 'fase 2', 'no es prioridad']),
    ('could', ['sería bueno', 'sería ideal', 'estaría bien', 'podría', 'ojalá', 'opcional', 'si se puede',
               'de ser posible', 'también se podría']),
    ('should', ['debería', 'es importante', 'convendría', 'sería importante', 'se recomienda']),
    ('must', ['tiene que', 'tienen que', 'debe', 'deben', 'es obligatorio', 'es indispensable',
              'necesita', 'necesitan', 'es necesario', 'sí o sí', 'la idea es que']),
]


@dataclass
class Prioridad:
    valor: str        # must / should / could / wont
    evidencia: str    # expresión del texto que la motivó ('' si es el valor por defecto)


def prioridad_para(texto_origen, tipo):
    minusculas = texto_origen.lower()
    for valor, expresiones in EXPRESIONES_PRIORIDAD:
        for expresion in expresiones:
            if re.search(r'(?<!\w)' + re.escape(expresion) + r'(?!\w)', minusculas):
                return Prioridad(valor, expresion)
    # Sin pistas: lo funcional suele ser imprescindible; la calidad, negociable
    return Prioridad('must' if tipo == 'funcional' else 'should', '')


# --- Given-When-Then ---

@dataclass
class Criterio:
    dado: str
    cuando: str
    entonces: str


def _resto(enunciado):
    """Lo que sigue a 'deberá' en el enunciado EARS, sin el punto final."""
    m = re.search(r'deberá\s+(.+?)\.?$', enunciado.strip(), re.IGNORECASE)
    return m.group(1) if m else ''


def _sin_conector(condicion):
    texto = re.sub(r'^(cuando|si|mientras|en caso de que|siempre que|una vez que)\s+', '',
                   condicion.strip(), flags=re.IGNORECASE).rstrip(',.; ')
    return texto[:1].lower() + texto[1:]


def criterio_para(tipo, subcaracteristica, actor, accion, objeto, condicion, enunciado):
    actor_persona = actor and actor.lower() != 'sistema'
    dado = (f'el {actor.lower()} ha iniciado sesión en el sistema' if actor_persona
            else 'el sistema está en operación')
    resto = _resto(enunciado) or '[resultado esperado]'

    if tipo == 'no_funcional':
        return Criterio(
            dado='[condiciones de la prueba: carga, datos, entorno]',
            cuando=f'se ejecuta la prueba de {subcaracteristica.lower() or "calidad"}',
            entonces=f'se verifica que el sistema logra {resto}')

    if condicion:
        return Criterio(dado=dado, cuando=_sin_conector(condicion), entonces=f'el sistema debe {resto}')

    verbo = VERBOS_NORMALIZADOS.get(accion, accion) or '[acción]'
    objeto_art = con_articulo(objeto) or '[objeto]'
    quien = f'el {actor.lower()}' if actor_persona else 'el usuario'
    return Criterio(dado=dado, cuando=f'{quien} solicita {verbo} {objeto_art}',
                    entonces=f'el sistema permite {verbo} {objeto_art} y confirma la operación')
