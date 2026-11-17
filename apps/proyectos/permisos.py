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


def miembro_analista(user, proyecto):
    from .models import RolMiembro
    return (proyecto.proyectomiembro_set.filter(usuario_id=user.pk, rol_en_proyecto=RolMiembro.ANALISTA)
            .prefetch_related('modulos').first())


def es_lider(user, proyecto):
    """
    Analista líder del proyecto. Si el proyecto no tiene líder (datos
    anteriores a este cambio), todos sus analistas actúan como líderes.
    """
    miembro = miembro_analista(user, proyecto)
    if miembro is None:
        return False
    return miembro.es_lider or not proyecto.proyectomiembro_set.filter(es_lider=True).exists()


def puede_gestionar(user, proyecto):
    """Editar datos del proyecto y su equipo: Administrador, o el analista líder del proyecto."""
    return tiene_acceso(user, 'gestion_proyectos') and (es_administrador(user) or es_lider(user, proyecto))


def motivo_fuera_de_alcance(user, requisito):
    """
    Si el requisito no le corresponde al analista por su módulo, explica por qué
    (texto para mostrar); si le corresponde, devuelve ''. El líder, los
    analistas sin módulos asignados y los requisitos sin módulo no tienen límite.
    """
    proyecto = requisito.proyecto
    miembro = miembro_analista(user, proyecto)
    if miembro is None or es_lider(user, proyecto) or requisito.modulo_id is None:
        return ''
    modulos = {m.pk for m in miembro.modulos.all()}
    if not modulos or requisito.modulo_id in modulos:
        return ''
    responsables = [m.usuario.get_full_name() or m.usuario.username
                    for m in requisito.modulo.analistas.select_related('usuario')]
    a_cargo = ', '.join(responsables) if responsables else 'el analista líder'
    return f'{requisito.codigo} es del módulo {requisito.modulo}, a cargo de {a_cargo}.'


def modulos_a_cargo(user, proyecto):
    """
    Ids de los módulos a cargo del analista, o None si no tiene límite (líder o
    sin módulos asignados). Solo tiene sentido para analistas del proyecto.
    """
    miembro = miembro_analista(user, proyecto)
    if miembro is None or es_lider(user, proyecto):
        return None
    return {m.pk for m in miembro.modulos.all()} or None


def puede_editar_requisito(user, requisito):
    """Validar, editar y enviar el requisito: analista del proyecto con ese módulo a su cargo."""
    return (tiene_acceso(user, 'editar_requisitos') and miembro_analista(user, requisito.proyecto) is not None
            and not motivo_fuera_de_alcance(user, requisito))
