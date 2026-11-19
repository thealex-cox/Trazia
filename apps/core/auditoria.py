"""
Módulo de auditoría: consulta de la bitácora (RegistroActividad) para el Administrador.

Las acciones se agrupan en categorías para poder filtrar. Una acción que no
esté en CATEGORIAS cae en «Otros», así que añadir un `registrar` nuevo no
rompe nada.
"""

from datetime import datetime, time

from django.contrib.auth import get_user_model
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.db.models import Q
from django.dispatch import receiver
from django.utils import timezone

from .actividad import ip_de, registrar
from .models import RegistroActividad

# categoría: (nombre visible, color, acciones)
CATEGORIAS = {
    'sesion': ('Sesiones', 'secondary', ['iniciar_sesion', 'cerrar_sesion', 'ingreso_fallido', 'bloqueo_ingreso']),
    'cuentas': ('Cuentas y roles', 'danger', ['aprobar_cuenta', 'rechazar_cuenta', 'crear_usuario',
                                              'editar_usuario', 'cambiar_clave', 'pedir_clave',
                                              'restablecer_clave', 'desbloquear_cuenta', 'editar_perfil',
                                              'cambiar_foto', 'quitar_foto']),
    'catalogos': ('Catálogos', 'warning', ['crear_catalogo', 'editar_catalogo', 'eliminar_catalogo',
                                           'activar_catalogo', 'desactivar_catalogo']),
    'proyectos': ('Proyectos y equipo', 'primary', ['crear_proyecto', 'editar_proyecto', 'eliminar_proyecto',
                                                    'asignar_miembro', 'quitar_miembro']),
    'textos': ('Textos y procesamiento', 'info', ['cargar_fuente', 'eliminar_fuente', 'ejecutar_pipeline',
                                                  'reprocesar_pipeline', 'organizar_requisitos']),
    'requisitos': ('Requisitos', 'primary', ['aceptar_ears', 'editar_ears', 'rechazar_ears', 'regenerar_ears',
                                             'completar_marcadores', 'editar_atributos', 'criterio',
                                             'descartar_requisito', 'exportar_requisitos']),
    'revision': ('Revisión', 'success', ['enviar_revision', 'aprobar_requisito', 'observar_requisito',
                                         'resolver_observacion']),
    'srs': ('Documento SRS', 'success', ['generar_srs', 'aprobar_srs', 'glosario']),
}
CATEGORIA_DE = {accion: clave for clave, (_, _, acciones) in CATEGORIAS.items() for accion in acciones}
POR_PAGINA = 50


def categoria(accion):
    """(clave, nombre, color) de la categoría de una acción."""
    clave = CATEGORIA_DE.get(accion)
    if clave is None:
        return 'otros', 'Otros', 'secondary'
    nombre, color, _ = CATEGORIAS[clave]
    return clave, nombre, color


def _fecha(texto, fin=False):
    try:
        dia = datetime.strptime(texto, '%Y-%m-%d').date()
    except (TypeError, ValueError):
        return None
    return timezone.make_aware(datetime.combine(dia, time.max if fin else time.min))


def filtrar(parametros):
    """Registros que cumplen los filtros de la pantalla (GET). Devuelve (queryset, filtros limpios)."""
    filtros = {k: (parametros.get(k) or '').strip()
               for k in ('usuario', 'proyecto', 'categoria', 'desde', 'hasta', 'q')}
    registros = RegistroActividad.objects.select_related('usuario', 'proyecto', 'requisito')

    if filtros['usuario'] == 'ninguno':
        registros = registros.filter(usuario__isnull=True)
    elif filtros['usuario'].isdigit():
        registros = registros.filter(usuario_id=filtros['usuario'])
    if filtros['proyecto'] == 'ninguno':
        registros = registros.filter(proyecto_codigo='')
    elif filtros['proyecto']:
        registros = registros.filter(proyecto_codigo=filtros['proyecto'])
    if filtros['categoria'] in CATEGORIAS:
        registros = registros.filter(accion__in=CATEGORIAS[filtros['categoria']][2])
    elif filtros['categoria'] == 'otros':
        registros = registros.exclude(accion__in=CATEGORIA_DE)
    if desde := _fecha(filtros['desde']):
        registros = registros.filter(creado_en__gte=desde)
    if hasta := _fecha(filtros['hasta'], fin=True):
        registros = registros.filter(creado_en__lte=hasta)
    if filtros['q']:
        registros = registros.filter(Q(descripcion__icontains=filtros['q']) | Q(ip__icontains=filtros['q'])
                                     | Q(usuario__username__icontains=filtros['q']))
    return registros.order_by('-creado_en', '-pk'), filtros


def opciones_de_filtro():
    """Usuarios y códigos de proyecto que aparecen en la bitácora (incluye proyectos ya eliminados)."""
    usuarios = get_user_model().objects.filter(actividades__isnull=False).distinct().order_by('first_name',
                                                                                                'username')
    codigos = (RegistroActividad.objects.exclude(proyecto_codigo='').order_by('proyecto_codigo')
               .values_list('proyecto_codigo', flat=True).distinct())
    return {'usuarios': usuarios, 'codigos': list(codigos),
            'categorias': [(k, v[0]) for k, v in CATEGORIAS.items()] + [('otros', 'Otros')]}


# --- Sesiones: las registra Django mediante señales ---

@receiver(user_logged_in)
def _al_entrar(sender, request, user, **kwargs):
    registrar(user, None, 'iniciar_sesion', 'Inició sesión')


@receiver(user_logged_out)
def _al_salir(sender, request, user, **kwargs):
    if user is not None:
        if getattr(request, 'cierre_por_inactividad', False):
            registrar(user, None, 'cerrar_sesion', 'Su sesión se cerró por inactividad')
        else:
            registrar(user, None, 'cerrar_sesion', 'Cerró sesión')


@receiver(user_login_failed)
def _al_fallar(sender, credentials, request=None, **kwargs):
    intento = str(credentials.get('username') or credentials.get('email') or '¿?')[:80]
    entrada = registrar(None, None, 'ingreso_fallido', f'Intento de ingreso fallido como «{intento}»')
    if request is not None and entrada.ip is None:
        entrada.ip = ip_de(request)
        entrada.save(update_fields=['ip'])
