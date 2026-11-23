"""
Elige el motor de las fases 2 y 4 según el ModeloLenguaje de la ejecución:

    proveedor "Anthropic"            -> Claude (apps/nlp/claude.py)
    identificador_api "simulado"     -> reglas (clasificador.py / ears.py)

Las dos rutas devuelven los mismos objetos, así que el resto del pipeline no
sabe (ni necesita saber) cuál se usó.
"""

from . import claude, clasificador, ears, organizacion

SIMULADO = 'simulado'


class ProveedorNoSoportado(Exception):
    pass


def es_claude(modelo_lenguaje):
    return modelo_lenguaje.proveedor.strip().lower() == 'anthropic'


def validar(modelo_lenguaje):
    """Comprueba que el modelo se pueda usar ahora mismo (antes de empezar a procesar)."""
    if es_claude(modelo_lenguaje):
        if not claude.disponible(modelo_lenguaje.clave()):
            raise claude.ErrorClaude(claude.FALTA_CLAVE[:-1] + ', o elige el modelo simulado.')
    elif modelo_lenguaje.identificador_api != SIMULADO:
        raise ProveedorNoSoportado(f'El proveedor «{modelo_lenguaje.proveedor}» todavía no está integrado. '
                                   'Usa Claude o el modelo simulado.')


def clasificar(textos, modelo_lenguaje, taxonomia):
    """Fase 2 para todos los enunciados."""
    validar(modelo_lenguaje)
    if es_claude(modelo_lenguaje):
        return claude.clasificar_lote(textos, modelo_lenguaje.identificador_api, taxonomia,
                                      clave=modelo_lenguaje.clave())
    return [clasificador.clasificar(t) for t in textos]


def proponer(items, modelo_lenguaje, patrones):
    """Fase 4. `items` = [(DatosRequisito, nombre_de_patron_obligatorio | None)]."""
    validar(modelo_lenguaje)
    if es_claude(modelo_lenguaje):
        return claude.proponer_lote(items, modelo_lenguaje.identificador_api, patrones, clave=modelo_lenguaje.clave())
    return [ears.proponer(datos, patron) for datos, patron in items]


def sugerir_criterios(enunciado, datos, existentes, modelo_lenguaje):
    """Criterios Given-When-Then para un requisito: Claude propone varios; las reglas, uno."""
    validar(modelo_lenguaje)
    if es_claude(modelo_lenguaje):
        return claude.proponer_criterios(enunciado, datos, existentes, modelo_lenguaje.identificador_api,
                                         clave=modelo_lenguaje.clave())
    return [organizacion.criterio_para(datos.tipo, datos.subcaracteristica, datos.actor, datos.accion,
                                       datos.objeto, datos.condicion, enunciado)]


def sugerir_organizacion(enunciado, datos, caracteristica, modulos_existentes, modelo_lenguaje,
                         otros_requisitos=()):
    """
    Módulo y prioridad MoSCoW de un requisito y, con Claude, también sus atributos de ISO 29148
    (razón, riesgo, dificultad y dependencias). Devuelve un dict; el modelo simulado (reglas) solo
    propone módulo y prioridad: los demás atributos los completa el analista.
    """
    validar(modelo_lenguaje)
    if es_claude(modelo_lenguaje):
        return claude.proponer_organizacion(enunciado, datos, modulos_existentes, modelo_lenguaje.identificador_api,
                                            clave=modelo_lenguaje.clave(), otros_requisitos=otros_requisitos)
    modulo = organizacion.modulo_para(datos.tipo, caracteristica, datos.accion, datos.objeto, enunciado)
    prioridad = organizacion.prioridad_para(datos.texto_origen, datos.tipo)
    motivo = (f'El interesado dijo «{prioridad.evidencia}».' if prioridad.evidencia
              else 'Sin expresiones de prioridad en el texto: valor por defecto según el tipo de requisito.')
    return {'modulo': modulo, 'prioridad': prioridad.valor, 'justificacion': motivo}


def proponer_valores(enunciado, datos, items, modelo_lenguaje, sistema=''):
    """Valores para los [marcadores]. Las reglas no pueden inventarlos: dejan el campo vacío."""
    validar(modelo_lenguaje)
    if es_claude(modelo_lenguaje):
        return claude.proponer_valores(enunciado, datos, items, modelo_lenguaje.identificador_api, sistema,
                                       clave=modelo_lenguaje.clave())
    return [('', 'El modelo simulado no propone valores: escríbelo tú.') for _ in items]


def mensaje_de_error(error):
    """Texto para el usuario si el error viene del proveedor; None si es un error de programación."""
    if isinstance(error, (claude.ErrorClaude, ProveedorNoSoportado)):
        return str(error)
    return None
