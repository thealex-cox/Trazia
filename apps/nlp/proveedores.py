"""
Elige el motor de las fases 2 y 4 según el ModeloLenguaje de la ejecución:

    proveedor "Anthropic"            -> Claude (apps/nlp/claude.py)
    identificador_api "simulado"     -> reglas (clasificador.py / ears.py)

Las dos rutas devuelven los mismos objetos, así que el resto del pipeline no
sabe (ni necesita saber) cuál se usó.
"""

from . import claude, clasificador, ears

SIMULADO = 'simulado'


class ProveedorNoSoportado(Exception):
    pass


def es_claude(modelo_lenguaje):
    return modelo_lenguaje.proveedor.strip().lower() == 'anthropic'


def validar(modelo_lenguaje):
    """Comprueba que el modelo se pueda usar ahora mismo (antes de empezar a procesar)."""
    if es_claude(modelo_lenguaje):
        if not claude.disponible():
            raise claude.ErrorClaude('Falta la clave de la API de Anthropic: agrega ANTHROPIC_API_KEY al archivo .env '
                                     'y reinicia el servidor, o elige el modelo simulado.')
    elif modelo_lenguaje.identificador_api != SIMULADO:
        raise ProveedorNoSoportado(f'El proveedor «{modelo_lenguaje.proveedor}» todavía no está integrado. '
                                   'Usa Claude o el modelo simulado.')


def clasificar(textos, modelo_lenguaje, taxonomia):
    """Fase 2 para todos los enunciados."""
    validar(modelo_lenguaje)
    if es_claude(modelo_lenguaje):
        return claude.clasificar_lote(textos, modelo_lenguaje.identificador_api, taxonomia)
    return [clasificador.clasificar(t) for t in textos]


def proponer(items, modelo_lenguaje, patrones):
    """Fase 4. `items` = [(DatosRequisito, nombre_de_patron_obligatorio | None)]."""
    validar(modelo_lenguaje)
    if es_claude(modelo_lenguaje):
        return claude.proponer_lote(items, modelo_lenguaje.identificador_api, patrones)
    return [ears.proponer(datos, patron) for datos, patron in items]


def mensaje_de_error(error):
    """Texto para el usuario si el error viene del proveedor; None si es un error de programación."""
    if isinstance(error, (claude.ErrorClaude, ProveedorNoSoportado)):
        return str(error)
    return None
