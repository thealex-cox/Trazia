"""
Sección "Mi trabajo" del panel: lo que cada rol tiene pendiente al entrar.

Las gráficas de calidad (apps/core/metricas.py) son comunes a todos los roles; esto
responde la pregunta propia de cada uno: "¿qué tengo que hacer hoy?".

    para(user) -> {'rol', 'tarjetas': [Tarjeta...], 'listas': [{'titulo', 'url', 'filas', 'vacio'}]}

Cada tarjeta lleva a la pantalla donde se resuelve (con los filtros ya puestos).
"""

from dataclasses import dataclass
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from apps.core.opciones import EstadoFlujo
from apps.cuentas.roles import ADMINISTRADOR, ANALISTA, REVISOR, rol_de
from apps.proyectos.models import RolMiembro, SituacionProyecto, filtro_situacion
from apps.proyectos.permisos import modulos_a_cargo, proyectos_visibles

ESPERA_LARGA = 3  # días en revisión a partir de los cuales un requisito se considera demorado
LIMITE_LISTA = 5


@dataclass
class Tarjeta:
    valor: int
    etiqueta: str
    icono: str
    color: str          # primary, info, warning, danger, success
    url: str = ''
    ayuda: str = ''

    @property
    def atencion(self):
        """Resaltar la tarjeta: hay algo que hacer y es de los colores de alerta."""
        return bool(self.valor) and self.color in ('warning', 'danger')


def para(user):
    rol = rol_de(user)
    if rol == ANALISTA:
        return {'rol': rol, **_analista(user)}
    if rol == REVISOR:
        return {'rol': rol, **_revisor(user)}
    if rol == ADMINISTRADOR:
        return {'rol': rol, **_administrador(user)}
    return None


# --- Analista ---

def _mis_requisitos(user):
    """Requisitos que el analista puede trabajar: los de sus proyectos, limitados a sus módulos si los tiene."""
    from apps.requisitos.models import Requisito
    condicion = Q(pk__in=[])
    proyectos = proyectos_visibles(user).filter(
        proyectomiembro__usuario=user, proyectomiembro__rol_en_proyecto=RolMiembro.ANALISTA)
    for proyecto in proyectos:
        modulos = modulos_a_cargo(user, proyecto)
        if modulos is None:
            condicion |= Q(proyecto=proyecto)
        else:
            condicion |= Q(proyecto=proyecto) & (Q(modulo_id__in=modulos) | Q(modulo__isnull=True))
    return Requisito.objects.filter(condicion)


def _analista(user):
    from apps.requisitos.models import Defecto
    from apps.revision import flujo
    from apps.revision.models import EstadoObservacion, Observacion

    mios = _mis_requisitos(user)
    editables = mios.filter(estado__in=flujo.ENVIABLES)
    por_validar = editables.filter(enunciado_final='')
    observaciones = (Observacion.objects.filter(requisito__in=mios, estado=EstadoObservacion.ABIERTA)
                     .select_related('autor__perfil', 'requisito__proyecto', 'funcion_revision'))
    listos = [r for r in editables.select_related('proyecto', 'modulo').prefetch_related('criterios')
              if not flujo.problemas_para_enviar(r)]
    defectos = Defecto.objects.filter(requisito__in=editables, resuelto=False)
    en_revision = mios.filter(estado=EstadoFlujo.EN_REVISION).count()

    primero = por_validar.select_related('proyecto').order_by('proyecto__codigo', 'codigo').first()
    proyectos_listos = {r.proyecto for r in listos}
    return {
        'tarjetas': [
            Tarjeta(por_validar.count(), 'Requisitos por validar', 'bi-pencil-square', 'primary',
                    reverse('requisitos:detalle', args=[primero.proyecto_id, primero.codigo]) if primero else '',
                    'Sin enunciado EARS validado todavía.'),
            Tarjeta(observaciones.count(), 'Observaciones por resolver', 'bi-chat-left-text', 'warning',
                    '#mis-observaciones', 'Te las devolvieron los revisores.'),
            Tarjeta(len(listos), 'Listos para enviar', 'bi-send', 'success',
                    reverse('requisitos:lista', args=[next(iter(proyectos_listos)).pk])
                    if len(proyectos_listos) == 1 else '',
                    'Cumplen los controles: puedes enviarlos a revisión.'),
            Tarjeta(defectos.count(), 'Defectos sin resolver', 'bi-exclamation-triangle', 'danger', '',
                    'En tus requisitos en borrador u observados.'),
        ],
        'listas': [{
            'id': 'mis-observaciones',
            'titulo': 'Observaciones que te devolvieron',
            'filas': [{
                'titulo': f'{o.requisito.codigo} · {o.get_categoria_display()}',
                'texto': o.texto,
                'detalle': f'{o.requisito.proyecto.codigo} · '
                           f'{o.autor.get_full_name() or o.autor.username}'
                           f'{f" ({o.funcion_revision})" if o.funcion_revision else ""}',
                'fecha': o.creado_en,
                'url': reverse('requisitos:detalle', args=[o.requisito.proyecto_id, o.requisito.codigo]),
                'usuario': o.autor,
            } for o in observaciones[:LIMITE_LISTA]],
            'vacio': 'No tienes observaciones abiertas.'
                     + (f' {en_revision} requisito{"s" if en_revision != 1 else ""} tuyo'
                        f'{"s" if en_revision != 1 else ""} esperan a los revisores.' if en_revision else ''),
        }],
    }


# --- Revisor ---

def _revisor(user):
    from apps.requisitos.models import Requisito
    from apps.revision import flujo
    from apps.revision.models import DecisionDictamen, DictamenRequisito

    en_revision = (Requisito.objects.filter(proyecto__in=proyectos_visibles(user), estado=EstadoFlujo.EN_REVISION)
                   .select_related('proyecto', 'modulo'))
    pendientes = flujo.marcar_enviado_en(flujo.pendientes_de(user, en_revision))
    pendientes.sort(key=lambda r: r.enviado_en)
    demorados = sum(1 for r in pendientes if r.dias_espera >= ESPERA_LARGA)

    inicio_mes = timezone.localtime().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    del_mes = DictamenRequisito.objects.filter(revisor=user, creado_en__gte=inicio_mes)
    aprobados = del_mes.filter(decision=DecisionDictamen.APROBADO).count()
    observados = del_mes.exclude(decision=DecisionDictamen.APROBADO).count()

    bandeja = reverse('revision:bandeja')
    return {
        'tarjetas': [
            Tarjeta(len(pendientes), 'Esperan mi dictamen', 'bi-inbox', 'primary', bandeja,
                    'Requisitos que tu función aún no revisa.'),
            Tarjeta(demorados, f'Llevan más de {ESPERA_LARGA} días', 'bi-hourglass-split', 'danger',
                    f'{bandeja}?espera={ESPERA_LARGA}&orden=antiguos', 'Conviene revisarlos primero.'),
            Tarjeta(aprobados, 'Aprobé este mes', 'bi-patch-check', 'success', '',
                    f'Desde el {inicio_mes:%d/%m}.'),
            Tarjeta(observados, 'Observé este mes', 'bi-chat-left-text', 'info', '',
                    'Devueltos al analista para corregir.'),
        ],
        'listas': [{
            'id': 'mas-antiguos',
            'titulo': 'Los que más tiempo esperan',
            'url': f'{bandeja}?orden=antiguos',
            'filas': [{
                'titulo': f'{r.codigo} · {r.get_prioridad_display() or "Sin prioridad"}',
                'texto': r.enunciado_final,
                'detalle': f'{r.proyecto.codigo}{f" · {r.modulo}" if r.modulo else ""}',
                'fecha': r.enviado_en,
                'demorado': r.dias_espera >= ESPERA_LARGA,
                'url': reverse('requisitos:detalle', args=[r.proyecto_id, r.codigo]),
            } for r in pendientes[:LIMITE_LISTA]],
            'vacio': 'Nada espera tu dictamen. ¡Bandeja al día!',
        }],
    }


# --- Administrador ---

def _administrador(user):
    from apps.cuentas import solicitudes
    from apps.proyectos.models import Proyecto
    from apps.requisitos.models import Requisito

    pendientes = solicitudes.pendientes()
    atrasados = Proyecto.objects.filter(filtro_situacion(SituacionProyecto.ATRASADO)).select_related('cliente')
    hace_30 = timezone.now() - timedelta(days=30)
    activos = get_user_model().objects.filter(is_active=True, last_login__gte=hace_30).count()
    en_revision = Requisito.objects.filter(estado=EstadoFlujo.EN_REVISION).count()
    usuarios = reverse('cuentas:usuarios')
    proyectos = reverse('proyectos:lista')
    return {
        'tarjetas': [
            Tarjeta(pendientes.count(), 'Solicitudes de cuenta', 'bi-person-plus', 'warning',
                    f'{usuarios}#solicitudes', 'Personas esperando que apruebes su acceso.'),
            Tarjeta(atrasados.count(), 'Proyectos atrasados', 'bi-calendar-x', 'danger',
                    f'{proyectos}?situacion={SituacionProyecto.ATRASADO}', 'Pasaron su fecha fin estimada.'),
            Tarjeta(activos, 'Usuarios activos', 'bi-people', 'primary', usuarios, 'Ingresaron en los últimos 30 días.'),
            Tarjeta(en_revision, 'Requisitos en revisión', 'bi-clipboard-check', 'info', reverse('revision:bandeja'),
                    'Esperando a los revisores.'),
        ],
        'listas': [
            {
                'id': 'solicitudes-pendientes',
                'titulo': 'Solicitudes de cuenta pendientes',
                'url': f'{usuarios}#solicitudes',
                'filas': [{
                    'titulo': s.usuario.get_full_name() or s.usuario.email,
                    'texto': f'Pide ser {s.rol_solicitado}',
                    'detalle': s.organizacion,
                    'fecha': s.creada_en,
                    'url': f'{usuarios}#solicitudes',
                } for s in pendientes[:LIMITE_LISTA]],
                'vacio': 'No hay solicitudes esperando.',
            },
            {
                'id': 'proyectos-atrasados',
                'titulo': 'Proyectos atrasados',
                'url': f'{proyectos}?situacion={SituacionProyecto.ATRASADO}',
                'filas': [{
                    'titulo': f'{p.codigo} · {p.nombre}',
                    'texto': '',
                    'detalle': f'{p.cliente} · debía terminar el {p.fecha_fin_estimada:%d/%m/%Y}',
                    'demorado': True,
                    'url': reverse('proyectos:detalle', args=[p.pk]),
                } for p in atrasados.order_by('fecha_fin_estimada')[:LIMITE_LISTA]],
                'vacio': 'Todos los proyectos van a tiempo.',
            },
        ],
    }
