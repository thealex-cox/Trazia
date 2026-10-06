from apps.cuentas.roles import ACCESOS, rol_de

from .datos_demo import PENDIENTES_REVISION


def plataforma(request):
    """Datos globales disponibles en todas las plantillas."""
    contexto = {'NOMBRE_PLATAFORMA': 'Trazia', 'pendientes_revision': PENDIENTES_REVISION}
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
    return contexto
