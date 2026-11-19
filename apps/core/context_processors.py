from apps.cuentas.models import foto_url_de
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
            'foto': foto_url_de(user),
            'correo': user.email,
            'rol': rol or 'Sin rol asignado',
        }
        from apps.cuentas.sesion import restante_segundos
        contexto['sesion_restante'] = restante_segundos(request)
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
    """
    Insignia del menú. Para un revisor: los requisitos que esperan el dictamen
    de su función. Para quien solo supervisa: todos los que están en revisión.
    """
    from apps.core.opciones import EstadoFlujo
    from apps.cuentas.roles import tiene_acceso
    from apps.proyectos.permisos import proyectos_visibles
    from apps.requisitos.models import Requisito
    from apps.revision import flujo
    en_revision = Requisito.objects.filter(proyecto__in=proyectos_visibles(user), estado=EstadoFlujo.EN_REVISION)
    if not tiene_acceso(user, 'revisar'):
        return en_revision.count()
    return len(flujo.pendientes_de(user, en_revision.select_related('proyecto')))
