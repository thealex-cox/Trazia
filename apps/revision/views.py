from django.contrib import messages
from django.db.models import Count, Max, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme, urlencode
from django.views.decorators.http import require_POST

from apps.catalogos.models import FuncionRevision
from apps.core.busqueda import patron
from apps.core.opciones import EstadoFlujo
from apps.cuentas.roles import acceso, tiene_acceso
from apps.proyectos.models import Modulo
from apps.proyectos.permisos import motivo_fuera_de_alcance, obtener_proyecto, proyectos_visibles
from apps.requisitos.models import Prioridad, Requisito, TipoRequisito

from . import flujo
from .forms import ObservacionForm
from .models import CategoriaObservacion, EstadoObservacion, Observacion


def _volver(request, por_defecto):
    """Regresa a la página indicada en 'siguiente' (si es de este sitio) o a la ruta por defecto."""
    destino = request.POST.get('siguiente', '')
    if destino and url_has_allowed_host_and_scheme(destino, allowed_hosts={request.get_host()}):
        return redirect(destino)
    return redirect(por_defecto)


def _requisito(request, pk, codigo):
    proyecto = obtener_proyecto(request, pk)
    return get_object_or_404(proyecto.requisitos.select_related('proyecto'), codigo=codigo)


# --- Revisor ---

FILTROS = ('q', 'proyecto', 'modulo', 'tipo', 'prioridad', 'funcion', 'ronda', 'defectos', 'espera', 'ver', 'orden')
ORDENES = [('codigo', 'Proyecto y código'), ('antiguos', 'Más tiempo esperando'),
           ('recientes', 'Enviados recientemente'), ('prioridad', 'Prioridad (Must primero)')]
RONDAS = [('primera', 'Primera revisión'), ('reenviados', 'Reenviados tras observación')]
DEFECTOS = [('con', 'Con defectos sin resolver'), ('sin', 'Sin defectos pendientes')]
ESPERAS = [('3', 'Más de 3 días'), ('7', 'Más de 7 días'), ('15', 'Más de 15 días')]
PESO_PRIORIDAD = {'must': 0, 'should': 1, 'could': 2, 'wont': 3}


def _enviado_en(requisitos):
    """Cuándo se envió cada requisito a la ronda actual (último 'enviar_revision' de la bitácora)."""
    from apps.core.models import RegistroActividad
    fechas = dict(RegistroActividad.objects.filter(accion='enviar_revision', requisito__in=requisitos)
                  .values('requisito_id').annotate(ultima=Max('creado_en')).values_list('requisito_id', 'ultima'))
    ahora = timezone.now()
    for r in requisitos:
        r.enviado_en = fechas.get(r.pk) or r.actualizado_en  # sin registro (datos antiguos): última edición
        r.dias_espera = (ahora - r.enviado_en).days


def _consulta(filtros, **cambios):
    """Query string con los filtros actuales y los cambios indicados (sin los vacíos)."""
    return urlencode({k: v for k, v in {**filtros, **cambios}.items() if v not in ('', None)})


def _etiquetas(filtros, proyectos, modulos, funciones):
    """Filtros activos como [(texto, url que lo quita)] para mostrarlos como chips."""
    nombres = {
        'proyecto': {str(p.pk): p.codigo for p in proyectos},
        'modulo': {str(m.pk): m.nombre for m in modulos},
        'tipo': dict(TipoRequisito.choices),
        'prioridad': dict(Prioridad.choices),
        'funcion': {str(f.pk): f'Pendiente de {f.nombre}' for f in funciones},
        'ronda': dict(RONDAS), 'defectos': dict(DEFECTOS), 'espera': dict(ESPERAS),
    }
    etiquetas = []
    if filtros['q']:
        etiquetas.append((f'“{filtros["q"]}”', '?' + _consulta(filtros, q='')))
    for clave, opciones in nombres.items():
        if filtros[clave] in opciones:
            cambios = {clave: ''}
            if clave == 'proyecto':
                cambios['modulo'] = ''  # el módulo pertenece al proyecto
            etiquetas.append((opciones[filtros[clave]], '?' + _consulta(filtros, **cambios)))
    return etiquetas


@acceso('revision')
def bandeja(request):
    """
    Requisitos en revisión, con filtros. Por defecto, el revisor ve solo los que esperan su dictamen;
    con ver=todos ve también los que esperan a otras funciones (en solo lectura).
    """
    filtros = {k: request.GET.get(k, '').strip() for k in FILTROS}
    visibles = proyectos_visibles(request.user)
    proyectos = list(visibles.annotate(
        en_revision=Count('requisitos', filter=Q(requisitos__estado=EstadoFlujo.EN_REVISION)),
        observados=Count('requisitos', filter=Q(requisitos__estado=EstadoFlujo.OBSERVADO)),
        aprobados=Count('requisitos', filter=Q(requisitos__estado=EstadoFlujo.APROBADO)),
        total=Count('requisitos'),
    ).filter(total__gt=0))

    pendientes = Requisito.objects.filter(proyecto__in=visibles, estado=EstadoFlujo.EN_REVISION)
    # Filtros que resuelve la base de datos
    if filtros['proyecto'].isdigit():
        pendientes = pendientes.filter(proyecto_id=filtros['proyecto'])
    if filtros['modulo'].isdigit():
        pendientes = pendientes.filter(modulo_id=filtros['modulo'])
    if filtros['tipo'] in TipoRequisito.values:
        pendientes = pendientes.filter(tipo=filtros['tipo'])
    if filtros['prioridad'] in Prioridad.values:
        pendientes = pendientes.filter(prioridad=filtros['prioridad'])
    if filtros['q']:
        buscado = patron(filtros['q'])
        pendientes = pendientes.filter(
            Q(codigo__iregex=buscado) | Q(enunciado_final__iregex=buscado) | Q(fragmentos__texto__iregex=buscado)
            | Q(modulo__nombre__iregex=buscado))
    if filtros['ronda'] == 'primera':
        pendientes = pendientes.exclude(observaciones__isnull=False)
    elif filtros['ronda'] == 'reenviados':
        pendientes = pendientes.filter(observaciones__isnull=False)
    if filtros['defectos'] == 'con':
        pendientes = pendientes.filter(defectos__resuelto=False)
    elif filtros['defectos'] == 'sin':
        pendientes = pendientes.exclude(defectos__resuelto=False)
    pendientes = list(pendientes.distinct().select_related(
        'proyecto', 'modulo', 'patron_ears', 'subcaracteristica_calidad__caracteristica_calidad'
    ).prefetch_related('criterios', 'fragmentos', 'defectos__tipo_defecto', 'observaciones__autor__perfil',
                       'observaciones__funcion_revision').order_by('proyecto__codigo', 'codigo'))
    _enviado_en(pendientes)

    # Filtros que dependen del avance por función o de la fecha de envío
    revisa = tiene_acceso(request.user, 'revisar')
    ver_todos = not revisa or filtros['ver'] == 'todos'
    miembros, requisitos, mios = {}, [], 0
    for r in pendientes:
        if r.proyecto_id not in miembros:
            miembros[r.proyecto_id] = flujo.revisores_del_proyecto(r.proyecto)
        r.funciones = flujo.estado_revision(r, miembros[r.proyecto_id])
        r.defectos_abiertos = sum(1 for d in r.defectos.all() if not d.resuelto)  # usa el prefetch
        r.mi_fila = flujo.fila_del_revisor(r, request.user, miembros[r.proyecto_id]) if revisa else None
        mios += bool(r.mi_fila)
        if not (r.mi_fila or ver_todos):
            continue
        if filtros['funcion'].isdigit() and not any(
                f['funcion'] and str(f['funcion'].pk) == filtros['funcion'] and not f['aprobada']
                for f in r.funciones):
            continue
        if filtros['espera'].isdigit() and r.dias_espera < int(filtros['espera']):
            continue
        requisitos.append(r)

    if filtros['orden'] == 'antiguos':
        requisitos.sort(key=lambda r: r.enviado_en)
    elif filtros['orden'] == 'recientes':
        requisitos.sort(key=lambda r: r.enviado_en, reverse=True)
    elif filtros['orden'] == 'prioridad':
        requisitos.sort(key=lambda r: PESO_PRIORIDAD.get(r.prioridad, 9))  # estable: conserva proyecto y código

    # Tarjetas de proyecto: activan o quitan el filtro de proyecto sin perder los demás
    for p in proyectos:
        p.activo = filtros['proyecto'] == str(p.pk)
        p.url_filtro = '?' + _consulta(filtros, proyecto='' if p.activo else p.pk, modulo='')

    modulos = Modulo.objects.filter(proyecto__in=visibles, requisitos__estado=EstadoFlujo.EN_REVISION)
    if filtros['proyecto'].isdigit():
        modulos = modulos.filter(proyecto_id=filtros['proyecto'])
    modulos = list(modulos.select_related('proyecto').distinct().order_by('proyecto__codigo', 'nombre'))
    funciones = list(FuncionRevision.objects.filter(activa=True).order_by('orden', 'nombre'))
    hay_filtros = any(filtros[k] for k in FILTROS if k not in ('ver', 'orden'))
    return render(request, 'revision/bandeja.html', {
        'proyectos': proyectos,
        'filtros': filtros,
        'hay_filtros': hay_filtros,
        'etiquetas': _etiquetas(filtros, proyectos, modulos, funciones),
        'url_ver': {'mios': '?' + _consulta(filtros, ver=''), 'todos': '?' + _consulta(filtros, ver='todos')},
        'limpiar': '?' + _consulta({'ver': filtros['ver'], 'orden': filtros['orden']}),
        'requisitos': requisitos,
        'revisa': revisa,
        'mios': mios,
        'total_en_revision': len(pendientes),
        # Lo que espera a otras funciones (el revisor ya dictaminó o no le corresponde)
        'en_otras_funciones': len(pendientes) - len(requisitos) if revisa and not ver_todos and not hay_filtros else 0,
        'opciones': {
            'modulos': modulos,
            'tipos': TipoRequisito.choices,
            'prioridades': Prioridad.choices,
            'funciones': funciones,
            'rondas': RONDAS, 'defectos': DEFECTOS, 'esperas': ESPERAS, 'ordenes': ORDENES,
        },
        'observaciones': Observacion.objects.filter(
            requisito__proyecto__in=visibles
        ).select_related('autor__perfil', 'requisito__proyecto')[:8],
        'categorias': CategoriaObservacion.choices,
    })


@acceso('revisar')
@require_POST
def aprobar(request, pk, codigo):
    requisito = _requisito(request, pk, codigo)
    try:
        completo = flujo.aprobar(requisito, request.user, request.POST.get('comentario', ''),
                                 request.POST.getlist('verificado'))
        if completo:
            messages.success(request, f'{codigo} aprobado.')
        else:
            faltan = [f['nombre'] for f in flujo.estado_revision(requisito) if not f['aprobada']]
            messages.success(request, f'Registraste tu aprobación de {codigo}. Falta: {", ".join(faltan)}.')
    except flujo.TransicionInvalida as error:
        messages.error(request, str(error))
    return _volver(request, 'revision:bandeja')


@acceso('revisar')
@require_POST
def observar(request, pk, codigo):
    requisito = _requisito(request, pk, codigo)
    form = ObservacionForm(request.POST)
    if not form.is_valid():
        messages.error(request, ' '.join(e for lista in form.errors.values() for e in lista))
        return _volver(request, 'revision:bandeja')
    try:
        flujo.observar(requisito, request.user, form.cleaned_data['categoria'], form.cleaned_data['texto'],
                       form.cleaned_data['solicitar_cambio'], request.POST.getlist('incumplido'))
        messages.warning(request, f'{codigo} observado: vuelve al analista para su corrección.')
    except flujo.TransicionInvalida as error:
        messages.error(request, str(error))
    return _volver(request, 'revision:bandeja')


# --- Analista ---

@acceso('editar_requisitos')
@require_POST
def enviar(request, pk, codigo):
    requisito = _requisito(request, pk, codigo)
    motivo = motivo_fuera_de_alcance(request.user, requisito)
    if motivo:
        messages.error(request, f'No puedes enviarlo: {motivo}')
        return redirect('requisitos:detalle', pk=pk, codigo=codigo)
    enviados, omitidos = flujo.enviar([requisito], request.user)
    if enviados:
        messages.success(request, f'{codigo} enviado a revisión. Queda bloqueado para edición hasta que '
                                  'los revisores lo aprueben o lo observen.')
    else:
        messages.error(request, f'{codigo} no se puede enviar: ' + ' '.join(omitidos[codigo]))
    return redirect('requisitos:detalle', pk=pk, codigo=codigo)


@acceso('editar_requisitos')
@require_POST
def enviar_listos(request, pk):
    """Envía a revisión los requisitos del proyecto (de los módulos del analista) que cumplen los controles."""
    proyecto = obtener_proyecto(request, pk)
    candidatos = [r for r in proyecto.requisitos.filter(estado__in=flujo.ENVIABLES)
                  .select_related('proyecto', 'modulo').prefetch_related('criterios')
                  if not motivo_fuera_de_alcance(request.user, r)]
    enviados, omitidos = flujo.enviar(candidatos, request.user)
    if enviados:
        messages.success(request, f'{len(enviados)} requisito(s) enviados a revisión. Quedan bloqueados para '
                                  'edición hasta que los revisores los aprueben o los observen.')
    if omitidos:
        detalle = '; '.join(f'{codigo}: {problemas[0]}' for codigo, problemas in list(omitidos.items())[:5])
        messages.warning(request, f'{len(omitidos)} sin enviar. {detalle}')
    return redirect('requisitos:lista', pk=pk)


@acceso('editar_requisitos')
@require_POST
def resolver_observacion(request, pk, codigo, observacion_pk):
    requisito = _requisito(request, pk, codigo)
    observacion = get_object_or_404(requisito.observaciones, pk=observacion_pk, estado=EstadoObservacion.ABIERTA)
    motivo = motivo_fuera_de_alcance(request.user, requisito)
    if motivo:
        messages.error(request, f'No puedes resolverla: {motivo}')
        return redirect('requisitos:detalle', pk=pk, codigo=codigo)
    flujo.resolver_observacion(observacion, request.user)
    messages.success(request, 'Observación marcada como resuelta.')
    return redirect('requisitos:detalle', pk=pk, codigo=codigo)
