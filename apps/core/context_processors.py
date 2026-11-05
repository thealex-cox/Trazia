from apps.cuentas.roles import ACCESOS, rol_de

from .avisos import avisos_de


def plataforma(request):
    """Datos globales disponibles en todas las plantillas."""
    contexto = {'NOMBRE_PLATAFORMA': 'Trazia', 'pendientes_revision': 0}
    user = getattr(request, 'user', None)
    if user and user.is_authenticated:
        rol = rol_de(user)
        nombre = user.get_full_name() or user.get_username()
        contexto['usuario_actual'] = {
            'nombre': nombre,
            'nombre_corto': user.first_name or user.get_username(),
            'iniciales': ''.join(p[0] for p in nombre.split()[:2]).upper(),
            'correo': user.email,
            'rol': rol or 'Sin rol asignado',
        }
        contexto['puede'] = {modulo: rol in roles for modulo, (_, roles) in ACCESOS.items()}
        contexto['proyecto_actual'] = _proyecto_actual(request)
        contexto['avisos'], contexto['avisos_nuevos'] = avisos_de(user)
        if contexto['puede']['revision']:
            contexto['pendientes_revision'] = _pendientes_revision(request.user)
    return contexto


def _proyecto_actual(request):
    """Último proyecto abierto en la sesión (lo guarda permisos.obtener_proyecto). Alimenta el menú lateral."""
    pk = request.session.get('proyecto_actual')
    if not pk:
        return None
    from apps.proyectos.permisos import proyectos_visibles  # import local: evita ciclo al cargar apps
    return proyectos_visibles(request.user).filter(pk=pk).first()


def _pendientes_revision(user):
    """Requisitos en revisión de los proyectos que el usuario puede ver (insignia del menú)."""
    from apps.core.opciones import EstadoFlujo
    from apps.proyectos.permisos import proyectos_visibles
    from apps.requisitos.models import Requisito
    return Requisito.objects.filter(proyecto__in=proyectos_visibles(user), estado=EstadoFlujo.EN_REVISION).count()
