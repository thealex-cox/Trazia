from django.contrib import messages
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.core.opciones import EstadoFlujo
from apps.cuentas.roles import acceso, tiene_acceso
from apps.proyectos.permisos import motivo_fuera_de_alcance, obtener_proyecto, proyectos_visibles
from apps.requisitos.models import Requisito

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

@acceso('revision')
def bandeja(request):
    proyectos = proyectos_visibles(request.user).annotate(
        en_revision=Count('requisitos', filter=Q(requisitos__estado=EstadoFlujo.EN_REVISION)),
        observados=Count('requisitos', filter=Q(requisitos__estado=EstadoFlujo.OBSERVADO)),
        aprobados=Count('requisitos', filter=Q(requisitos__estado=EstadoFlujo.APROBADO)),
        total=Count('requisitos'),
    ).filter(total__gt=0)

    seleccionado = request.GET.get('proyecto', '')
    pendientes = Requisito.objects.filter(
        proyecto__in=proyectos_visibles(request.user), estado=EstadoFlujo.EN_REVISION,
    ).select_related('proyecto', 'modulo', 'patron_ears', 'subcaracteristica_calidad__caracteristica_calidad'
    ).prefetch_related('criterios', 'fragmentos', 'defectos__tipo_defecto', 'observaciones__autor',
                       'observaciones__funcion_revision')
    if seleccionado.isdigit():
        pendientes = pendientes.filter(proyecto_id=seleccionado)
    pendientes = list(pendientes.order_by('proyecto__codigo', 'codigo'))

    # Cada requisito con el avance por función; el revisor solo ve los que esperan a su función
    revisa = tiene_acceso(request.user, 'revisar')
    miembros, requisitos = {}, []
    for r in pendientes:
        if r.proyecto_id not in miembros:
            miembros[r.proyecto_id] = flujo.revisores_del_proyecto(r.proyecto)
        r.funciones = flujo.estado_revision(r, miembros[r.proyecto_id])
        r.mi_fila = flujo.fila_del_revisor(r, request.user, miembros[r.proyecto_id]) if revisa else None
        if r.mi_fila or not revisa:
            requisitos.append(r)

    return render(request, 'revision/bandeja.html', {
        'proyectos': proyectos,
        'seleccionado': seleccionado,
        'requisitos': requisitos,
        # Lo que espera a otras funciones (el revisor ya dictaminó o no le corresponde)
        'en_otras_funciones': len(pendientes) - len(requisitos),
        'observaciones': Observacion.objects.filter(
            requisito__proyecto__in=proyectos_visibles(request.user)
        ).select_related('autor', 'requisito__proyecto')[:8],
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
        messages.success(request, f'{codigo} enviado a revisión.')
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
        messages.success(request, f'{len(enviados)} requisito(s) enviados a revisión.')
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
