"""
Notificaciones de la campanita.

No hay una tabla de notificaciones: se arman con el historial (RegistroActividad). Un usuario ve lo que
otras personas hicieron en los proyectos que puede ver, solo las acciones de la lista AVISOS.
Varias acciones seguidas iguales (p. ej. enviar 5 requisitos a revisión) se juntan en un solo aviso.
"""

from datetime import timedelta

from django.urls import reverse
from django.utils import timezone
from django.utils.timesince import timesince

from .models import AvisosVistos, RegistroActividad

DIAS = 30            # antigüedad máxima de un aviso
MAXIMO = 10          # avisos que se muestran en la lista
AGRUPAR = timedelta(minutes=30)  # acciones iguales más cercanas que esto forman un solo aviso

# accion: (icono, color, frase para un grupo de n requisitos o None si no se agrupa)
AVISOS = {
    'enviar_revision': ('bi-send', 'info', 'envió {n} requisitos a revisión'),
    'aprobar_requisito': ('bi-check-circle', 'success', 'aprobó {n} requisitos'),
    'observar_requisito': ('bi-chat-left-text', 'warning', 'observó {n} requisitos'),
    'resolver_observacion': ('bi-check2-square', 'info', 'resolvió {n} observaciones'),
    'generar_srs': ('bi-file-earmark-text', 'primary', None),
    'aprobar_srs': ('bi-patch-check', 'success', None),
    'asignar_miembro': ('bi-person-plus', 'primary', None),
    'quitar_miembro': ('bi-person-dash', 'danger', None),
    'crear_proyecto': ('bi-folder-plus', 'primary', None),
    'cargar_fuente': ('bi-cloud-upload', 'primary', 'cargó {n} textos'),
    'ejecutar_pipeline': ('bi-cpu', 'primary', None),
    'reprocesar_pipeline': ('bi-arrow-repeat', 'primary', None),
}


def _enlace(registro):
    if registro.requisito_id:
        return reverse('requisitos:detalle', args=[registro.proyecto_id, registro.requisito.codigo])
    if registro.accion in ('generar_srs', 'aprobar_srs'):
        return reverse('documentos:srs', args=[registro.proyecto_id])
    return reverse('proyectos:detalle', args=[registro.proyecto_id])


def _visto_hasta(user):
    vistos = AvisosVistos.objects.filter(usuario=user).first()
    return vistos.visto_hasta if vistos else None


def avisos_de(user):
    """Devuelve (lista de avisos, cuántos no ha visto)."""
    from apps.proyectos.permisos import proyectos_visibles  # import local: evita ciclo al cargar apps

    registros = (RegistroActividad.objects
                 .filter(proyecto__in=proyectos_visibles(user), accion__in=AVISOS,
                         creado_en__gte=timezone.now() - timedelta(days=DIAS))
                 .exclude(usuario=user)
                 .select_related('usuario', 'proyecto', 'requisito')
                 .order_by('-creado_en')[:MAXIMO * 10])

    avisos = []
    for r in registros:  # del más reciente al más antiguo
        anterior = avisos[-1] if avisos else None
        if (anterior and AVISOS[r.accion][2] and anterior['accion'] == r.accion
                and anterior['usuario_id'] == r.usuario_id and anterior['proyecto_id'] == r.proyecto_id
                and anterior['_desde'] - r.creado_en <= AGRUPAR):
            anterior['n'] += 1
            anterior['_desde'] = r.creado_en
            continue
        if len(avisos) == MAXIMO:
            break
        icono, color, _ = AVISOS[r.accion]
        avisos.append({
            'accion': r.accion, 'usuario_id': r.usuario_id, 'proyecto_id': r.proyecto_id,
            'quien': r.usuario.get_full_name() or r.usuario.username,
            'descripcion': r.descripcion, 'proyecto': r.proyecto.nombre,
            'icono': icono, 'color': color, 'fecha': r.creado_en, '_desde': r.creado_en,
            'url': _enlace(r), 'n': 1,
        })

    avisos = sorted(avisos + _solicitudes_de_cuenta(user), key=lambda a: a['fecha'], reverse=True)[:MAXIMO]
    visto = _visto_hasta(user)
    revisa = puede_revisar(user)
    for a in avisos:
        if a['n'] > 1:
            a['descripcion'] = AVISOS[a['accion']][2].format(n=a['n']).capitalize()
            a['url'] = _enlace_grupo(a['accion'], a['proyecto_id'], revisa)
        a['nuevo'] = visto is None or a['fecha'] > visto
        a['cuando'] = ('ahora' if timezone.now() - a['fecha'] < timedelta(minutes=1)
                       else f'hace {timesince(a["fecha"], depth=1)}')
    return avisos, sum(a['nuevo'] for a in avisos)


def _solicitudes_de_cuenta(user):
    """Para el administrador: cada solicitud de acceso pendiente es un aviso."""
    from apps.cuentas.models import EstadoSolicitud, SolicitudCuenta
    from apps.cuentas.roles import tiene_acceso
    if not tiene_acceso(user, 'usuarios'):
        return []
    pendientes = (SolicitudCuenta.objects.filter(estado=EstadoSolicitud.PENDIENTE,
                                                 creada_en__gte=timezone.now() - timedelta(days=DIAS))
                  .select_related('usuario')[:MAXIMO])
    return [{
        'accion': 'solicitud_cuenta', 'usuario_id': s.usuario_id, 'proyecto_id': None,
        'quien': s.usuario.get_full_name() or s.usuario.email,
        'descripcion': f'Pidió acceso como {s.rol_solicitado}', 'proyecto': s.organizacion,
        'icono': 'bi-person-plus', 'color': 'warning', 'fecha': s.creada_en, '_desde': s.creada_en,
        'url': reverse('cuentas:usuarios') + '#solicitudes', 'n': 1,
    } for s in pendientes]


def _enlace_grupo(accion, proyecto_id, revisa):
    if accion == 'enviar_revision' and revisa:
        return reverse('revision:bandeja')
    if accion in ('enviar_revision', 'aprobar_requisito', 'observar_requisito', 'resolver_observacion'):
        return reverse('requisitos:lista', args=[proyecto_id])
    return reverse('proyectos:detalle', args=[proyecto_id])


def puede_revisar(user):
    from apps.cuentas.roles import ACCESOS, rol_de
    return rol_de(user) in ACCESOS['revision'][1]


def marcar_vistos(user):
    AvisosVistos.objects.update_or_create(usuario=user, defaults={'visto_hasta': timezone.now()})
