"""Registro del historial de cambios (tabla core_registro_actividad)."""

from .models import RegistroActividad


def registrar(usuario, proyecto, accion, descripcion, requisito=None):
    """
    Guarda una entrada en el historial del proyecto.

    `accion` es una etiqueta corta para filtrar (p. ej. 'crear_proyecto');
    `descripcion` es la frase que se muestra en pantalla.
    """
    return RegistroActividad.objects.create(
        usuario=usuario, proyecto=proyecto, requisito=requisito,
        accion=accion, descripcion=descripcion[:255],
    )
