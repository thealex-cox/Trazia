"""
Roles de la plataforma (RBAC) y matriz de acceso por módulo.

Los roles se implementan como grupos de Django. Esta matriz es la única
fuente de verdad: la usan el decorador de vistas, el menú lateral y la
pantalla de usuarios.
"""

from functools import wraps

from django.core.exceptions import PermissionDenied

ADMINISTRADOR = 'Administrador'
ANALISTA = 'Analista de requisitos'
REVISOR = 'Revisor / Interesado'

ROLES = [ADMINISTRADOR, ANALISTA, REVISOR]
TODOS = ROLES

# módulo -> (nombre visible, roles con acceso)
ACCESOS = {
    'dashboard': ('Panel de métricas', TODOS),
    'proyectos': ('Proyectos', TODOS),
    'gestion_proyectos': ('Crear proyectos y asignar equipo', [ADMINISTRADOR, ANALISTA]),
    'ayuda': ('Ayuda: roles y flujo', TODOS),
    'ingesta': ('Ingesta de texto', [ADMINISTRADOR, ANALISTA]),
    'pipeline': ('Pipeline NLP', [ADMINISTRADOR, ANALISTA]),
    'requisitos': ('Requisitos', TODOS),
    'editar_requisitos': ('Validar y editar requisitos (EARS)', [ADMINISTRADOR, ANALISTA]),
    'trazabilidad': ('Matriz de trazabilidad', TODOS),
    'srs': ('Documento SRS', TODOS),
    'generar_srs': ('Generar versiones del SRS y editar el glosario', [ADMINISTRADOR, ANALISTA]),
    'aprobar_srs': ('Aprobar la versión final del SRS', [ADMINISTRADOR, REVISOR]),
    'revision': ('Bandeja de revisión', [ADMINISTRADOR, REVISOR]),
    'usuarios': ('Usuarios y roles', [ADMINISTRADOR]),
    'catalogos': ('Catálogos y configuración del asistente', [ADMINISTRADOR]),
    'asistente': ('Asistente virtual (consulta tus proyectos)', TODOS),
}


def rol_de(user):
    """Rol principal del usuario (primer grupo). Un superusuario sin grupo es Administrador."""
    if not user.is_authenticated:
        return None
    grupo = user.groups.filter(name__in=ROLES).first()
    if grupo:
        return grupo.name
    return ADMINISTRADOR if user.is_superuser else None


def tiene_acceso(user, modulo):
    return rol_de(user) in ACCESOS[modulo][1]


def acceso(modulo):
    """Restringe una vista a los roles definidos en ACCESOS[modulo]."""
    def decorador(vista):
        @wraps(vista)
        def envoltura(request, *args, **kwargs):
            if not tiene_acceso(request.user, modulo):
                raise PermissionDenied(ACCESOS[modulo][0])
            return vista(request, *args, **kwargs)
        return envoltura
    return decorador
