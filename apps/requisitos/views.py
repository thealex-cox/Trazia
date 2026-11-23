import csv

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.catalogos.models import ModeloLenguaje, PatronEars
from apps.core.actividad import registrar
from apps.core.busqueda import patron
from apps.core.opciones import EstadoFlujo
from apps.cuentas.roles import acceso, tiene_acceso
from apps.nlp import ears, proveedores
from apps.nlp.claude import ErrorClaude
from apps.nlp.proveedores import ProveedorNoSoportado
from apps.proyectos.permisos import (miembro_analista, modulos_a_cargo, motivo_fuera_de_alcance,
                                     obtener_proyecto, puede_editar_requisito)
from apps.revision import flujo
from apps.revision.models import CategoriaObservacion

from . import historial, marcadores, normalizacion, organizacion
from .forms import AtributosForm, CriterioForm, DecisionEarsForm
from .models import Prioridad, TipoRequisito


FILTROS_LISTA = ('q', 'tipo', 'modulo', 'prioridad', 'estado', 'mios')


def _filtrar(request, proyecto, requisitos):
    """Aplica los filtros de la lista (?q=&tipo=&modulo=&prioridad=&estado=&mios=). La usan la lista y el Excel."""
    filtros = {k: request.GET.get(k, '').strip() for k in FILTROS_LISTA}
    # Analista con módulos asignados: puede ver solo los suyos (y los que aún no tienen módulo)
    mis_modulos = modulos_a_cargo(request.user, proyecto) if miembro_analista(request.user, proyecto) else None
    if filtros['mios'] and mis_modulos:
        requisitos = requisitos.filter(Q(modulo_id__in=mis_modulos) | Q(modulo__isnull=True))
    if filtros['q']:
        requisitos = requisitos.filter(
            Q(codigo__iregex=patron(filtros['q'])) | Q(enunciado_final__iregex=patron(filtros['q']))
            | Q(fragmentos__texto__iregex=patron(filtros['q']))).distinct()
    for campo in ('tipo', 'prioridad', 'estado'):
        if filtros[campo]:
            requisitos = requisitos.filter(**{campo: filtros[campo]})
    if filtros['modulo'].isdigit():
        requisitos = requisitos.filter(modulo_id=filtros['modulo'])
    return requisitos, filtros, mis_modulos


@acceso('requisitos')
def lista(request, pk):
    proyecto = obtener_proyecto(request, pk)
    requisitos, filtros, mis_modulos = _filtrar(request, proyecto, proyecto.requisitos.select_related(
        'modulo', 'patron_ears', 'subcaracteristica_calidad__caracteristica_calidad'
    ).prefetch_related('defectos__tipo_defecto'))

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
        'plantillas': PatronEars.objects.filter(activo=True),   # ayuda «?» de los patrones EARS
        'primer_pendiente': sin_validar.values_list('codigo', flat=True).first(),
        'pendientes': sin_validar.count(),
        'listos_para_enviar': sum(1 for r in proyecto.requisitos.filter(estado__in=flujo.ENVIABLES)
                                  .select_related('proyecto', 'modulo').prefetch_related('criterios')
                                  if not flujo.problemas_para_enviar(r) and puede_editar_requisito(request.user, r)),
        'mis_modulos': mis_modulos,
        'consulta': request.GET.urlencode(),  # el Excel exporta lo mismo que se ve
    })


@acceso('requisitos')
def lista_xlsx(request, pk):
    """
    Requisitos del proyecto en Excel, con los mismos filtros que la lista. Tres hojas: Requisitos
    (una fila por requisito), Criterios de aceptación (una fila por criterio) e Información (proyecto,
    filtros aplicados, quién y cuándo exportó).
    """
    from django.db.models import Max

    from apps.core.xlsx import TIPO_XLSX, Libro
    from apps.revision.models import EstadoObservacion

    proyecto = obtener_proyecto(request, pk)
    requisitos, filtros, _ = _filtrar(request, proyecto, proyecto.requisitos.select_related(
        'modulo', 'patron_ears', 'actor', 'subcaracteristica_calidad__caracteristica_calidad'))
    requisitos = list(requisitos.annotate(
        defectos_abiertos=Count('defectos', filter=Q(defectos__resuelto=False), distinct=True),
        observaciones_abiertas=Count('observaciones', filter=Q(observaciones__estado=EstadoObservacion.ABIERTA),
                                     distinct=True),
        version=Max('versiones__numero'),
    ).prefetch_related('criterios', 'fragmentos').order_by('codigo'))

    quien = request.user.get_full_name() or request.user.username
    libro = Libro(titulo=f'Requisitos de {proyecto.codigo} · {proyecto.nombre}', autor=quien)
    hoja = libro.hoja('Requisitos', [
        ('ID', 10), ('Tipo', 13), ('Característica ISO/IEC 25010', 26, 'ajustar'), ('Patrón EARS', 16),
        ('Enunciado', 70, 'ajustar'), ('Texto de origen', 50, 'ajustar'), ('Módulo', 20, 'ajustar'),
        ('Prioridad', 10), ('Estado', 13), ('Actor', 16), ('Criterios', 10), ('Defectos sin resolver', 12),
        ('Observaciones abiertas', 14), ('Ronda de revisión', 11), ('Versión', 9), ('Creado', 17),
        ('Última modificación', 17)])
    for r in requisitos:
        sub = r.subcaracteristica_calidad
        hoja.fila([
            r.codigo, r.get_tipo_display(), f'{sub.caracteristica_calidad.nombre} / {sub.nombre}' if sub else '',
            r.patron_ears.nombre if r.patron_ears else '', r.enunciado_final or '(sin validar)',
            ' | '.join(f.texto for f in r.fragmentos.all()), r.modulo.nombre if r.modulo else '',
            r.get_prioridad_display() if r.prioridad else '', r.get_estado_display(),
            r.actor.nombre if r.actor else '', len(r.criterios.all()), r.defectos_abiertos,
            r.observaciones_abiertas, r.ronda_revision, r.version, r.creado_en, r.actualizado_en])

    criterios = libro.hoja('Criterios de aceptación', [
        ('ID', 10), ('N.º', 6), ('Dado', 45, 'ajustar'), ('Cuando', 45, 'ajustar'), ('Entonces', 50, 'ajustar')])
    for r in requisitos:
        for n, c in enumerate(r.criterios.all(), start=1):
            criterios.fila([r.codigo, n, c.dado, c.cuando, c.entonces])

    etiquetas = {'q': 'Búsqueda', 'tipo': 'Tipo', 'modulo': 'Módulo', 'prioridad': 'Prioridad', 'estado': 'Estado',
                 'mios': 'Solo mis módulos'}
    legibles = {'tipo': dict(TipoRequisito.choices), 'prioridad': dict(Prioridad.choices),
                'estado': dict(EstadoFlujo.choices),
                'modulo': {str(m.pk): m.nombre for m in proyecto.modulos.all()}, 'mios': {'1': 'Sí'}}
    aplicados = [f'{etiquetas[k]}: {legibles.get(k, {}).get(v, v)}' for k, v in filtros.items() if v]
    info = libro.hoja('Información', [('Dato', 24), ('Valor', 70, 'ajustar')])
    for fila in (('Proyecto', f'{proyecto.codigo} · {proyecto.nombre}'), ('Cliente', str(proyecto.cliente)),
                 ('Requisitos exportados', len(requisitos)),
                 ('Filtros aplicados', '; '.join(aplicados) or 'Ninguno: todos los requisitos'),
                 ('Exportado por', quien), ('Fecha de exportación', timezone.now()),
                 ('Normas', 'ISO/IEC/IEEE 29148:2018 · redacción EARS · calidad ISO/IEC 25010')):
        info.fila(fila)

    n = len(requisitos)
    registrar(request.user, proyecto, 'exportar_requisitos', f'Exportó {n} requisito{"s" if n != 1 else ""} a Excel')
    respuesta = HttpResponse(libro.guardar(), content_type=TIPO_XLSX)
    respuesta['Content-Disposition'] = (f'attachment; filename="{proyecto.codigo}_requisitos_'
                                        f'{timezone.localdate():%Y%m%d}.xlsx"')
    return respuesta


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
    return requisito.estado in ESTADOS_EDITABLES and puede_editar_requisito(request.user, requisito)


@acceso('requisitos')
def detalle(request, pk, codigo):
    proyecto, requisito = _requisito(request, pk, codigo)
    editable = _puede_editar(request, requisito)
    form_atributos = AtributosForm(instance=requisito) if editable else None
    # «Sugerir con IA» de módulo y prioridad: rellena el formulario una vez; se guarda con «Guardar atributos»
    organizacion_sugerida = request.session.pop(f'organizacion_sugerida_{requisito.pk}', None) if editable else None
    if organizacion_sugerida:
        form_atributos.initial.update(modulo_nombre=organizacion_sugerida['modulo'],
                                      prioridad=organizacion_sugerida['prioridad'])
        if organizacion_sugerida.get('con_atributos_iso'):  # solo Claude propone los atributos de ISO 29148
            codigos = organizacion_sugerida.get('dependencias') or []
            dependencias = list(proyecto.requisitos.filter(codigo__in=codigos).exclude(pk=requisito.pk))
            organizacion_sugerida['dependencias'] = [d.codigo for d in dependencias]  # para el recuadro
            form_atributos.initial.update(justificacion=organizacion_sugerida.get('razon', ''),
                                          riesgo=organizacion_sugerida.get('riesgo', ''),
                                          dificultad=organizacion_sugerida.get('dificultad', ''),
                                          dependencias=dependencias)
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
        'criterios_sugeridos': _sugeridos(request, requisito) if editable else None,
        'observaciones': requisito.observaciones.select_related('autor', 'resuelta_por', 'funcion_revision'),
        'versiones': requisito.versiones.select_related('autor')[:4],
        'total_versiones': requisito.versiones.count(),
        'plantillas': PatronEars.objects.filter(activo=True),
        'editable': editable,
        'form_atributos': form_atributos,
        'organizacion_sugerida': organizacion_sugerida,
        'valores_propuestos': request.session.get(f'valores_propuestos_{requisito.pk}') if editable else None,
        'marcadores_criterios': editable and bool(marcadores.pendientes(requisito, marcadores.CRITERIOS)),
        'actores': proyecto.actores.all(),
        'modulos': proyecto.modulos.all(),
        'anterior': codigos[i - 1] if i > 0 else None,
        'siguiente': codigos[i + 1] if i + 1 < len(codigos) else None,
        'tiene_marcadores': ears.tiene_marcadores(requisito.enunciado_final),
        # Parte 7: flujo de revisión
        'problemas_envio': flujo.problemas_para_enviar(requisito) if editable else [],
        'fuera_de_alcance': motivo_fuera_de_alcance(request.user, requisito)
                            if tiene_acceso(request.user, 'editar_requisitos') else '',
        # La fila de la función que le toca dictaminar al usuario (None si no le toca)
        'mi_fila': flujo.fila_del_revisor(requisito, request.user) if tiene_acceso(request.user, 'revisar') else None,
        'funciones_revision': flujo.estado_revision(requisito) if requisito.estado != EstadoFlujo.BORRADOR else [],
        'dictamenes': requisito.dictamenes.select_related('revisor', 'funcion_revision'),
        'categorias': CategoriaObservacion.choices,
    })


def _bloquear_si_no_editable(request, requisito):
    if not tiene_acceso(request.user, 'editar_requisitos'):
        raise PermissionDenied('Validar y editar requisitos')
    motivo = motivo_fuera_de_alcance(request.user, requisito)
    if motivo:
        messages.error(request, f'No puedes modificarlo: {motivo}')
        return True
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
        _quitar_sugerido(request, requisito, request.POST.get('sugerencia'))
        if request.POST.get('sugerencia') is not None:
            verbo = 'Agregó (sugerido por IA)'
        registrar(request.user, proyecto, 'criterio', f'{verbo} un criterio de aceptación de {codigo}', requisito)
        messages.success(request, 'Criterio de aceptación guardado.')
    else:
        messages.error(request, 'Completa Dado, Cuando y Entonces.')
    return redirect(f"{reverse('requisitos:detalle', args=[pk, codigo])}#criterios")


# Las sugerencias viven en la sesión hasta que el analista las agrega o las descarta
def _clave_sugeridos(requisito):
    return f'criterios_sugeridos_{requisito.pk}'


def _sugeridos(request, requisito):
    datos = request.session.get(_clave_sugeridos(requisito))
    if not datos:
        return None
    notas = datos.get('notas', {})
    lista = [(i, c, notas.get(str(i), [])) for i, c in enumerate(datos['lista'])]
    return {'modelo': datos['modelo'], 'valores_de': datos.get('valores_de'), 'lista': lista,
            'con_marcadores': any(c and ears.tiene_marcadores(' '.join(c.values())) for _, c, _ in lista)}


def _quitar_sugerido(request, requisito, indice):
    datos = request.session.get(_clave_sugeridos(requisito))
    if not datos or indice is None or not str(indice).isdigit() or int(indice) >= len(datos['lista']):
        return
    datos['lista'][int(indice)] = None  # se conserva la posición de las demás
    if any(datos['lista']):
        request.session[_clave_sugeridos(requisito)] = datos
    else:
        request.session.pop(_clave_sugeridos(requisito))


@require_POST
def sugerir_criterios(request, pk, codigo):
    """Pide criterios Given-When-Then a la IA (o a las reglas) y los muestra para revisar."""
    proyecto, requisito = _requisito(request, pk, codigo)
    destino = f"{reverse('requisitos:detalle', args=[pk, codigo])}#criterios"
    if _bloquear_si_no_editable(request, requisito):
        return redirect(destino)
    if request.POST.get('accion') == 'descartar':
        request.session.pop(_clave_sugeridos(requisito), None)
        return redirect(destino)
    if not requisito.enunciado_final:
        messages.error(request, 'Primero valida el enunciado EARS: los criterios se proponen a partir de él.')
        return redirect(destino)
    modelo = organizacion.modelo_para_criterios()
    if modelo is None:
        messages.error(request, 'No hay modelos de lenguaje activos. Activa uno en Catálogos.')
        return redirect(destino)
    try:
        lista = organizacion.sugerir_criterios(requisito, modelo)
    except (ErrorClaude, ProveedorNoSoportado) as error:
        messages.error(request, str(error))
        return redirect(destino)
    if not lista:
        messages.info(request, 'No hay criterios nuevos que sugerir: los propuestos ya están agregados.')
        return redirect(destino)
    datos = {'modelo': str(modelo), 'lista': lista}
    # Los [marcadores] se completan de una vez con valores propuestos (siguen siendo editables).
    # Las reglas no proponen valores: con el modelo simulado quedan los corchetes para escribirlos a mano.
    if proveedores.es_claude(modelo) and any(ears.tiene_marcadores(' '.join(c.values())) for c in lista):
        try:
            lista, notas, total = marcadores.completar_sugeridos(requisito, lista, modelo)
        except (ErrorClaude, ProveedorNoSoportado) as error:
            messages.warning(request, f'Se sugirieron los criterios, pero no se pudieron proponer valores: {error}')
        else:
            if total:
                datos.update(lista=lista, notas={str(i): n for i, n in notas.items()}, valores_de=str(modelo))
    request.session[_clave_sugeridos(requisito)] = datos
    return redirect(destino)


@require_POST
def sugerir_organizacion(request, pk, codigo):
    """Propone módulo y prioridad MoSCoW para este requisito (sin guardarlos)."""
    proyecto, requisito = _requisito(request, pk, codigo)
    if _bloquear_si_no_editable(request, requisito):
        return redirect('requisitos:detalle', pk=pk, codigo=codigo)
    if not requisito.enunciado_final:
        messages.error(request, 'Primero valida el enunciado EARS: el módulo y la prioridad se proponen a partir de él.')
        return redirect('requisitos:detalle', pk=pk, codigo=codigo)
    modelo = organizacion.modelo_para_criterios()
    if modelo is None:
        messages.error(request, 'No hay modelos de lenguaje activos. Activa uno en Catálogos.')
        return redirect('requisitos:detalle', pk=pk, codigo=codigo)
    try:
        request.session[f'organizacion_sugerida_{requisito.pk}'] = organizacion.sugerir_organizacion(requisito, modelo)
    except (ErrorClaude, ProveedorNoSoportado) as error:
        messages.error(request, str(error))
    return redirect('requisitos:detalle', pk=pk, codigo=codigo)


@require_POST
def proponer_valores(request, pk, codigo):
    """La IA propone un valor para cada [marcador]; el analista los confirma con «Aplicar valores»."""
    proyecto, requisito = _requisito(request, pk, codigo)
    clave = f'valores_propuestos_{requisito.pk}'
    if _bloquear_si_no_editable(request, requisito):
        return redirect('requisitos:detalle', pk=pk, codigo=codigo)
    accion = request.POST.get('accion')
    ambito = request.POST.get('ambito')
    if ambito not in (marcadores.ENUNCIADO, marcadores.CRITERIOS, 'sugeridos'):
        ambito = (request.session.get(clave) or {}).get('ambito', marcadores.ENUNCIADO)
    destino = reverse('requisitos:detalle', args=[pk, codigo]) + (
        '#valores' if ambito == marcadores.ENUNCIADO else '#criterios')
    if accion == 'descartar':
        request.session.pop(clave, None)
    elif ambito == 'sugeridos':
        return _valores_para_sugeridos(request, requisito, destino)
    elif accion == 'aplicar':
        datos = request.session.get(clave)
        if not datos:
            messages.error(request, 'No hay valores propuestos. Pulsa «Proponer valores».')
            return redirect('requisitos:detalle', pk=pk, codigo=codigo)
        valores = [request.POST.get(f'valor_{i}', '') for i in range(len(datos['items']))]
        try:
            total = marcadores.aplicar(requisito, request.user, datos['items'], valores, datos['modelo'])
        except marcadores.TextoCambiado as error:
            request.session.pop(clave, None)
            messages.error(request, str(error))
            return redirect('requisitos:detalle', pk=pk, codigo=codigo)
        request.session.pop(clave, None)
        if total:
            faltan = len(marcadores.pendientes(requisito))
            messages.success(request, f'Se completaron {total} marcador(es).'
                             + (f' Quedan {faltan} sin completar.' if faltan else ''))
        else:
            messages.info(request, 'No se completó ningún marcador: todos los valores estaban vacíos.')
    else:
        modelo = organizacion.modelo_para_criterios()
        if modelo is None:
            messages.error(request, 'No hay modelos de lenguaje activos. Activa uno en Catálogos.')
            return redirect('requisitos:detalle', pk=pk, codigo=codigo)
        try:
            items = marcadores.proponer(requisito, modelo, ambito)
        except (ErrorClaude, ProveedorNoSoportado) as error:
            messages.error(request, str(error))
            return redirect(destino)
        if items:
            request.session[clave] = {'modelo': str(modelo), 'items': items, 'ambito': ambito}
        else:
            messages.info(request, 'No hay marcadores pendientes.')
    return redirect(destino)


def _valores_para_sugeridos(request, requisito, destino):
    """Completa los marcadores de los criterios sugeridos que todavía no se agregaron."""
    clave = _clave_sugeridos(requisito)
    datos = request.session.get(clave)
    if not datos:
        messages.error(request, 'Ya no hay criterios sugeridos. Pulsa «Sugerir con IA».')
        return redirect(destino)
    modelo = organizacion.modelo_para_criterios()
    if modelo is None:
        messages.error(request, 'No hay modelos de lenguaje activos. Activa uno en Catálogos.')
        return redirect(destino)
    try:
        lista, notas, total = marcadores.completar_sugeridos(requisito, datos['lista'], modelo)
    except (ErrorClaude, ProveedorNoSoportado) as error:
        messages.error(request, str(error))
        return redirect(destino)
    if not total:
        messages.info(request, 'No se propusieron valores: escríbelos tú en cada criterio sugerido.')
        return redirect(destino)
    datos.update(lista=lista, notas={str(i): n for i, n in notas.items()}, valores_de=str(modelo))
    request.session[clave] = datos
    messages.success(request, f'Se propusieron {total} valor(es). Revísalos y agrega los criterios que sirvan.')
    return redirect(destino)


@require_POST
def eliminar_criterio(request, pk, codigo, criterio_pk):
    proyecto, requisito = _requisito(request, pk, codigo)
    if _bloquear_si_no_editable(request, requisito):
        return redirect('requisitos:detalle', pk=pk, codigo=codigo)
    get_object_or_404(requisito.criterios, pk=criterio_pk).delete()
    registrar(request.user, proyecto, 'criterio', f'Eliminó un criterio de aceptación de {codigo}', requisito)
    messages.success(request, 'Criterio eliminado.')
    return redirect(f"{reverse('requisitos:detalle', args=[pk, codigo])}#criterios")


@acceso('requisitos')
def historial_cambios(request, pk, codigo):
    """
    Control de cambios del requisito: cada versión con lo que cambió respecto a la anterior,
    y la comparación de dos versiones cualesquiera (?desde=N&hasta=M).
    """
    proyecto, requisito = _requisito(request, pk, codigo)
    versiones = historial.linea_de_tiempo(requisito)
    por_numero = {v.numero: v for v in versiones}
    desde, hasta = request.GET.get('desde', ''), request.GET.get('hasta', '')
    comparacion = None
    if desde.isdigit() and hasta.isdigit() and int(desde) in por_numero and int(hasta) in por_numero:
        a, b = sorted((int(desde), int(hasta)))
        comparacion = {'desde': por_numero[a], 'hasta': por_numero[b],
                       'cambios': historial.comparar(por_numero[a].datos, por_numero[b].datos)}
    return render(request, 'requisitos/historial.html', {
        'proyecto': proyecto,
        'requisito': requisito,
        'versiones': versiones,
        'comparacion': comparacion,
        'actividad': requisito.actividades.select_related('usuario')[:30],
    })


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
