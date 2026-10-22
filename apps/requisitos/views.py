import csv

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.catalogos.models import ModeloLenguaje, PatronEars
from apps.core.actividad import registrar
from apps.core.opciones import EstadoFlujo
from apps.cuentas.roles import acceso, tiene_acceso
from apps.nlp import ears
from apps.nlp.claude import ErrorClaude
from apps.nlp.proveedores import ProveedorNoSoportado
from apps.proyectos.permisos import obtener_proyecto
from apps.revision import flujo
from apps.revision.models import CategoriaObservacion

from . import normalizacion, organizacion
from .forms import AtributosForm, CriterioForm, DecisionEarsForm
from .models import Prioridad, TipoRequisito


@acceso('requisitos')
def lista(request, pk):
    proyecto = obtener_proyecto(request, pk)
    requisitos = proyecto.requisitos.select_related(
        'modulo', 'patron_ears', 'subcaracteristica_calidad__caracteristica_calidad'
    ).prefetch_related('defectos__tipo_defecto')

    filtros = {k: request.GET.get(k, '').strip() for k in ('q', 'tipo', 'modulo', 'prioridad', 'estado')}
    if filtros['q']:
        requisitos = requisitos.filter(
            Q(codigo__icontains=filtros['q']) | Q(enunciado_final__icontains=filtros['q'])
            | Q(fragmentos__texto__icontains=filtros['q'])).distinct()
    for campo in ('tipo', 'prioridad', 'estado'):
        if filtros[campo]:
            requisitos = requisitos.filter(**{campo: filtros[campo]})
    if filtros['modulo'].isdigit():
        requisitos = requisitos.filter(modulo_id=filtros['modulo'])

    sin_validar = proyecto.requisitos.filter(enunciado_final='', estado__in=ESTADOS_EDITABLES)
    conteo = dict(proyecto.requisitos.order_by().values_list('estado').annotate(n=Count('pk')))
    return render(request, 'requisitos/lista.html', {
        'proyecto': proyecto,
        'requisitos': requisitos.prefetch_related('fragmentos'),
        'filtros': filtros,
        'estados': [(valor, etiqueta, conteo.get(valor, 0)) for valor, etiqueta in EstadoFlujo.choices],
        'tipos': TipoRequisito.choices,
        'prioridades': Prioridad.choices,
        'modulos': proyecto.modulos.all(),
        'primer_pendiente': sin_validar.values_list('codigo', flat=True).first(),
        'pendientes': sin_validar.count(),
        'listos_para_enviar': sum(1 for r in proyecto.requisitos.filter(estado__in=flujo.ENVIABLES)
                                  .prefetch_related('criterios')
                                  if not flujo.problemas_para_enviar(r)),
    })


# --- Detalle y validación del analista (Parte 5) ---

ESTADOS_EDITABLES = (EstadoFlujo.BORRADOR, EstadoFlujo.OBSERVADO)


def _requisito(request, pk, codigo):
    proyecto = obtener_proyecto(request, pk)
    requisito = get_object_or_404(
        proyecto.requisitos.select_related('actor', 'modulo', 'patron_ears',
                                           'subcaracteristica_calidad__caracteristica_calidad'),
        codigo=codigo)
    return proyecto, requisito


def _puede_editar(request, requisito):
    return tiene_acceso(request.user, 'editar_requisitos') and requisito.estado in ESTADOS_EDITABLES


@acceso('requisitos')
def detalle(request, pk, codigo):
    proyecto, requisito = _requisito(request, pk, codigo)
    editable = _puede_editar(request, requisito)
    codigos = list(proyecto.requisitos.values_list('codigo', flat=True))
    i = codigos.index(requisito.codigo)
    return render(request, 'requisitos/detalle.html', {
        'proyecto': proyecto,
        'requisito': requisito,
        'sugerencia': normalizacion.sugerencia_vigente(requisito),
        'fragmentos': requisito.fragmentos.select_related('fuente_texto'),
        'defectos': requisito.defectos.select_related('tipo_defecto', 'regla_lexica'),
        'criterios': requisito.criterios.all(),
        'form_criterio': CriterioForm() if editable else None,
        'observaciones': requisito.observaciones.select_related('autor', 'resuelta_por'),
        'historial': requisito.actividades.select_related('usuario')[:6],
        'plantillas': PatronEars.objects.filter(activo=True),
        'editable': editable,
        'form_atributos': AtributosForm(instance=requisito) if editable else None,
        'actores': proyecto.actores.all(),
        'modulos': proyecto.modulos.all(),
        'anterior': codigos[i - 1] if i > 0 else None,
        'siguiente': codigos[i + 1] if i + 1 < len(codigos) else None,
        'tiene_marcadores': ears.tiene_marcadores(requisito.enunciado_final),
        # Parte 7: flujo de revisión
        'problemas_envio': flujo.problemas_para_enviar(requisito) if editable else [],
        'puede_revisar': tiene_acceso(request.user, 'revision') and requisito.estado == EstadoFlujo.EN_REVISION,
        'dictamenes': requisito.dictamenes.select_related('revisor'),
        'categorias': CategoriaObservacion.choices,
    })


def _bloquear_si_no_editable(request, requisito):
    if not tiene_acceso(request.user, 'editar_requisitos'):
        raise PermissionDenied('Validar y editar requisitos')
    if requisito.estado not in ESTADOS_EDITABLES:
        messages.error(request, f'{requisito.codigo} está {requisito.get_estado_display().lower()} '
                                'y no se puede modificar.')
        return True
    return False


@require_POST
def decision_ears(request, pk, codigo):
    proyecto, requisito = _requisito(request, pk, codigo)
    if _bloquear_si_no_editable(request, requisito):
        return redirect('requisitos:detalle', pk=pk, codigo=codigo)
    form = DecisionEarsForm(request.POST)
    if not form.is_valid():
        for errores in form.errors.values():
            messages.error(request, ' '.join(errores))
        return redirect('requisitos:detalle', pk=pk, codigo=codigo)

    accion, patron = form.cleaned_data['accion'], form.cleaned_data['patron']
    sugerencia = normalizacion.sugerencia_vigente(requisito)
    if accion == 'aceptar' and sugerencia:
        normalizacion.aceptar(requisito, request.user, sugerencia, patron)
        messages.success(request, f'Sugerencia aceptada para {codigo}.')
    elif accion == 'editar':
        if not normalizacion.guardar_edicion(requisito, request.user, form.cleaned_data['texto'], patron):
            messages.info(request, 'No hubo cambios: el texto es igual al enunciado actual. Escribe el nuevo '
                                   'texto en el cuadro «Enunciado (editable)» y pulsa «Guardar edición».')
            return redirect('requisitos:detalle', pk=pk, codigo=codigo)
        messages.success(request, f'Enunciado de {codigo} guardado.')
    elif accion == 'regenerar':
        ejecucion = proyecto.ejecuciones.first()
        modelo = ejecucion.modelo_lenguaje if ejecucion else ModeloLenguaje.objects.filter(activo=True).first()
        try:
            normalizacion.generar_sugerencia(requisito, modelo, patron)
        except (ErrorClaude, ProveedorNoSoportado) as error:
            messages.error(request, str(error))
            return redirect('requisitos:detalle', pk=pk, codigo=codigo)
        registrar(request.user, proyecto, 'regenerar_ears', f'Regeneró la sugerencia EARS de {codigo}', requisito)
        messages.success(request, f'Se generó una nueva sugerencia con {modelo}.')
    elif accion == 'rechazar' and sugerencia:
        normalizacion.rechazar(requisito, request.user, sugerencia)
        messages.info(request, 'Sugerencia rechazada. Escribe el enunciado y pulsa «Guardar edición».')
    else:
        messages.error(request, 'No hay una sugerencia pendiente para esa acción.')
        return redirect('requisitos:detalle', pk=pk, codigo=codigo)

    requisito.refresh_from_db()
    if accion in ('aceptar', 'editar') and ears.tiene_marcadores(requisito.enunciado_final):
        messages.warning(request, 'El enunciado tiene [marcadores] sin completar. '
                                  'Edítalo antes de enviarlo a revisión.')
    # "Guardar y siguiente": salta al próximo requisito sin validar
    if accion in ('aceptar', 'editar') and request.POST.get('continuar'):
        pendiente = proyecto.requisitos.filter(enunciado_final='', estado__in=ESTADOS_EDITABLES).first()
        if pendiente:
            return redirect('requisitos:detalle', pk=pk, codigo=pendiente.codigo)
    return redirect('requisitos:detalle', pk=pk, codigo=codigo)


@require_POST
def atributos(request, pk, codigo):
    proyecto, requisito = _requisito(request, pk, codigo)
    if _bloquear_si_no_editable(request, requisito):
        return redirect('requisitos:detalle', pk=pk, codigo=codigo)
    form = AtributosForm(request.POST, instance=requisito)
    if form.is_valid():
        form.save()
        registrar(request.user, proyecto, 'editar_atributos', f'Corrigió los atributos de {codigo}', requisito)
        messages.success(request, 'Atributos actualizados.')
    else:
        errores = '; '.join(e for lista in form.errors.values() for e in lista)
        messages.error(request, f'Revisa los atributos: {errores}')
    return redirect('requisitos:detalle', pk=pk, codigo=codigo)


@require_POST
def descartar(request, pk, codigo):
    proyecto, requisito = _requisito(request, pk, codigo)
    if _bloquear_si_no_editable(request, requisito):
        return redirect('requisitos:detalle', pk=pk, codigo=codigo)
    normalizacion.descartar(requisito, request.user)
    messages.success(request, f'{codigo} se descartó: su texto de origen quedó marcado como ruido.')
    return redirect('requisitos:lista', pk=pk)


@require_POST
def guardar_criterio(request, pk, codigo, criterio_pk=None):
    """Crea un criterio (sin criterio_pk) o edita uno existente."""
    proyecto, requisito = _requisito(request, pk, codigo)
    if _bloquear_si_no_editable(request, requisito):
        return redirect('requisitos:detalle', pk=pk, codigo=codigo)
    criterio = get_object_or_404(requisito.criterios, pk=criterio_pk) if criterio_pk else None
    form = CriterioForm(request.POST, instance=criterio)
    if form.is_valid():
        nuevo = form.save(commit=False)
        nuevo.requisito = requisito
        if criterio is None:
            nuevo.orden = organizacion.siguiente_orden(requisito)
        nuevo.save()
        verbo = 'Editó' if criterio else 'Agregó'
        registrar(request.user, proyecto, 'criterio', f'{verbo} un criterio de aceptación de {codigo}', requisito)
        messages.success(request, 'Criterio de aceptación guardado.')
    else:
        messages.error(request, 'Completa Dado, Cuando y Entonces.')
    return redirect(f"{reverse('requisitos:detalle', args=[pk, codigo])}#criterios")


@require_POST
def eliminar_criterio(request, pk, codigo, criterio_pk):
    proyecto, requisito = _requisito(request, pk, codigo)
    if _bloquear_si_no_editable(request, requisito):
        return redirect('requisitos:detalle', pk=pk, codigo=codigo)
    get_object_or_404(requisito.criterios, pk=criterio_pk).delete()
    registrar(request.user, proyecto, 'criterio', f'Eliminó un criterio de aceptación de {codigo}', requisito)
    messages.success(request, 'Criterio eliminado.')
    return redirect(f"{reverse('requisitos:detalle', args=[pk, codigo])}#criterios")


@acceso('trazabilidad')
def trazabilidad(request, pk):
    proyecto = obtener_proyecto(request, pk)
    requisitos = _requisitos_trazados(proyecto)
    modulos = list(proyecto.modulos.all())
    sin_modulo = any(r.modulo_id is None for r in requisitos)
    matriz = [{'modulo': m.nombre, 'celdas': [r.modulo_id == m.pk for r in requisitos]} for m in modulos]
    if sin_modulo:
        matriz.append({'modulo': 'Sin módulo', 'celdas': [r.modulo_id is None for r in requisitos]})
    return render(request, 'requisitos/trazabilidad.html', {
        'proyecto': proyecto,
        'requisitos': requisitos,
        'matriz': matriz,
    })


@acceso('trazabilidad')
def trazabilidad_csv(request, pk):
    """Matriz de trazabilidad en CSV (separado por ';' y con BOM para que Excel respete las tildes)."""
    proyecto = obtener_proyecto(request, pk)
    respuesta = HttpResponse(content_type='text/csv; charset=utf-8')
    respuesta['Content-Disposition'] = f'attachment; filename="{proyecto.codigo}_trazabilidad.csv"'
    respuesta.write('\ufeff')
    escritor = csv.writer(respuesta, delimiter=';')
    escritor.writerow(['ID', 'Tipo', 'Enunciado', 'Fuente', 'Posición', 'Texto de origen', 'Módulo',
                       'Prioridad', 'Criterios', 'Estado'])
    for r in _requisitos_trazados(proyecto):
        for f in r.fragmentos.all() or [None]:
            escritor.writerow([
                r.codigo, r.get_tipo_display(), r.enunciado_final,
                str(f.fuente_texto) if f else '', f'{f.posicion_inicio}-{f.posicion_fin}' if f else '',
                f.texto if f else '', r.modulo.nombre if r.modulo else '', r.get_prioridad_display(),
                len(r.criterios.all()), r.get_estado_display()])
    return respuesta


def _requisitos_trazados(proyecto):
    return list(proyecto.requisitos.select_related('modulo').prefetch_related(
        'criterios', 'fragmentos__fuente_texto').order_by('codigo'))
