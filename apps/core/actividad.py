"""
Registro de la bitácora de auditoría (tabla core_registro_actividad).

`registrar` se llama desde los servicios y las vistas. La IP se toma de la
petición en curso, que guarda `MiddlewareAuditoria`, para no tener que pasar
`request` por todas las capas.
"""

from contextvars import ContextVar

from .models import RegistroActividad

_ip_actual = ContextVar('ip_actual', default=None)


def ip_de(request):
    """IP del cliente. Detrás de un proxy, la primera de X-Forwarded-For."""
    reenviada = request.META.get('HTTP_X_FORWARDED_FOR', '')
    return (reenviada.split(',')[0].strip() or request.META.get('REMOTE_ADDR')) or None


class MiddlewareAuditoria:
    """Recuerda la IP de la petición para que `registrar` la guarde."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        marca = _ip_actual.set(ip_de(request))
        try:
            return self.get_response(request)
        finally:
            _ip_actual.reset(marca)


def registrar(usuario, proyecto, accion, descripcion, requisito=None):
    """
    Guarda una entrada en la bitácora.

    `proyecto` puede ser None para acciones de la plataforma (sesiones, cuentas, catálogos).
    `accion` es una etiqueta corta para filtrar (p. ej. 'crear_proyecto');
    `descripcion` es la frase que se muestra en pantalla.
    Si hay `requisito`, además se guarda su versión en el historial de cambios.
    """
    entrada = RegistroActividad.objects.create(
        usuario=usuario if usuario and usuario.is_authenticated else None,
        proyecto=proyecto, proyecto_codigo=proyecto.codigo if proyecto else '',
        requisito=requisito, accion=accion, descripcion=descripcion[:255], ip=_ip_actual.get(),
    )
    if requisito is not None:
        # Toda acción sobre un requisito deja su versión en el historial (si cambió algo)
        from apps.requisitos import historial  # import local: evita ciclo al cargar apps
        historial.capturar(requisito, usuario, accion, descripcion)
    return entrada
