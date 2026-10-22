"""
Acceso a nivel de proyecto.

La matriz de roles (apps/cuentas/roles.py) dice QUÉ pantallas ve cada rol.
Este módulo dice QUÉ PROYECTOS ve cada usuario:
  - El Administrador ve todos.
  - El Analista y el Revisor solo ven los proyectos donde son miembros.
"""

from django.shortcuts import get_object_or_404

from apps.cuentas.roles import ADMINISTRADOR, rol_de, tiene_acceso

from .models import Proyecto


def es_administrador(user):
    return rol_de(user) == ADMINISTRADOR


def proyectos_visibles(user):
    """Proyectos que el usuario puede ver."""
    proyectos = Proyecto.objects.select_related('cliente')
    if es_administrador(user):
        return proyectos
    return proyectos.filter(miembros=user).distinct()


def obtener_proyecto(request, pk):
    """
    Devuelve el proyecto o responde 404. Usar 404 (y no 403) evita revelar
    que existe un proyecto al que el usuario no pertenece.

    También lo recuerda como "proyecto actual" de la sesión para el menú lateral.
    """
    proyecto = get_object_or_404(proyectos_visibles(request.user), pk=pk)
    request.session['proyecto_actual'] = proyecto.pk
    return proyecto


def puede_gestionar(user, proyecto):
    """Editar datos del proyecto y su equipo: Administrador, o Analista miembro del proyecto."""
    return tiene_acceso(user, 'gestion_proyectos') and (
        es_administrador(user) or proyecto.miembros.filter(pk=user.pk).exists())
