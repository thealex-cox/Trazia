from collections import Counter

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.catalogos.models import PlantillaSrs, SeccionSrs
from apps.core.actividad import registrar
from apps.core.opciones import EstadoFlujo
from apps.cuentas.roles import acceso, tiene_acceso
from apps.proyectos.models import TerminoGlosario
from apps.proyectos.permisos import es_lider, obtener_proyecto

from . import srs, versiones
from .models import FormatoExportacion


def _proyecto_del_lider(request, pk):
    """Generar versiones del SRS y editar el glosario es tarea del analista líder del proyecto."""
    proyecto = obtener_proyecto(request, pk)
    if not es_lider(request.user, proyecto):
        raise PermissionDenied('Solo el analista líder del proyecto genera el SRS y edita el glosario.')
    return proyecto


def _plantilla_y_secciones(datos):
    """Lee la plantilla y las secciones elegidas (GET para la vista previa, POST al generar)."""
    plantillas = PlantillaSrs.objects.filter(activa=True)
    plantilla = plantillas.filter(pk=datos.get('plantilla') or 0).first() or plantillas.first()
    elegidas = [int(n) for n in datos.getlist('secciones') if n.isdigit()]
    if elegidas:
        secciones = list(SeccionSrs.objects.filter(numero__in=elegidas))
    else:
        secciones = versiones.secciones_por_defecto(plantilla)
    return plantilla, secciones


def _candidatos_glosario(proyecto):
    """Términos sugeridos: actores y núcleos de los objetos más frecuentes, que aún no estén definidos."""
    definidos = {t.lower() for t in proyecto.glosario.values_list('termino', flat=True)}
    candidatos = [a.nombre for a in proyecto.actores.all()]
    objetos = Counter(o.split()[0].capitalize() for o in proyecto.requisitos.values_list('objeto', flat=True) if o)
    candidatos += [o for o, _ in objetos.most_common(8)]
    return [c for c in dict.fromkeys(candidatos) if c.lower() not in definidos]


@acceso('srs')
def srs_vista(request, pk):
    proyecto = obtener_proyecto(request, pk)
    plantilla, secciones = _plantilla_y_secciones(request.GET)
    documento = srs.armar(proyecto, secciones)
    total = proyecto.requisitos.count()
    aprobados = proyecto.requisitos.filter(estado=EstadoFlujo.APROBADO).count()
    lider = tiene_acceso(request.user, 'generar_srs') and es_lider(request.user, proyecto)
    return render(request, 'documentos/srs.html', {
        'proyecto': proyecto,
        'documento': documento,
        'plantillas': PlantillaSrs.objects.filter(activa=True),
        'plantilla': plantilla,
        'todas_secciones': SeccionSrs.objects.all(),
        'elegidas': [s.numero for s in secciones],
        'resumida': list(versiones.SECCIONES_RESUMIDA),
        'siguiente_numero': versiones.siguiente_numero(proyecto),
        'versiones': proyecto.versiones_srs.select_related('generado_por', 'aprobado_por', 'plantilla_srs')
                                           .prefetch_related('exportaciones'),
        'total': total,
        'aprobados': aprobados,
        'glosario': proyecto.glosario.all(),
        'candidatos': _candidatos_glosario(proyecto) if lider else [],
        'es_lider': lider,
    })


@acceso('generar_srs')
@require_POST
def generar(request, pk):
    proyecto = _proyecto_del_lider(request, pk)
    plantilla, secciones = _plantilla_y_secciones(request.POST)
    try:
        version = versiones.generar(proyecto, request.user, plantilla, secciones,
                                    request.POST.get('numero', '').strip())
    except versiones.ErrorVersion as error:
        messages.error(request, str(error))
        return redirect('documentos:srs', pk=pk)
    tipo = 'como borrador (hay requisitos sin aprobar)' if version.es_borrador else 'como versión definitiva'
    messages.success(request, f'Versión {version.numero_version} generada {tipo}. Ya puedes descargar el DOCX y el PDF.')
    return redirect('documentos:srs', pk=pk)


@acceso('srs')
def descargar(request, pk, version_pk, formato):
    proyecto = obtener_proyecto(request, pk)
    version = get_object_or_404(proyecto.versiones_srs, pk=version_pk)
    if formato not in FormatoExportacion.values:
        raise Http404('Formato no disponible.')
    exportacion = version.exportaciones.filter(formato=formato).first()
    if exportacion is None:
        raise Http404('La versión no tiene ese archivo.')
    nombre = f'{proyecto.codigo}_SRS_v{version.numero_version}.{formato}'
    return FileResponse(exportacion.archivo.open('rb'), as_attachment=True, filename=nombre)


@acceso('aprobar_srs')
@require_POST
def aprobar(request, pk, version_pk):
    proyecto = obtener_proyecto(request, pk)
    version = get_object_or_404(proyecto.versiones_srs, pk=version_pk)
    try:
        versiones.aprobar(version, request.user)
        messages.success(request, f'Versión {version.numero_version} del SRS aprobada.')
    except versiones.ErrorVersion as error:
        messages.error(request, str(error))
    return redirect('documentos:srs', pk=pk)


# --- Glosario ---

@acceso('generar_srs')
@require_POST
def agregar_termino(request, pk):
    proyecto = _proyecto_del_lider(request, pk)
    termino = request.POST.get('termino', '').strip()[:80]
    definicion = request.POST.get('definicion', '').strip()
    if not termino or len(definicion) < 5:
        messages.error(request, 'Escribe el término y su definición.')
    elif proyecto.glosario.filter(termino__iexact=termino).exists():
        messages.error(request, f'«{termino}» ya está en el glosario.')
    else:
        TerminoGlosario.objects.create(proyecto=proyecto, termino=termino, definicion=definicion)
        registrar(request.user, proyecto, 'glosario', f'Agregó «{termino}» al glosario')
        messages.success(request, f'«{termino}» agregado al glosario.')
    return redirect(reverse('documentos:srs', args=[pk]) + '#glosario')


@acceso('generar_srs')
@require_POST
def eliminar_termino(request, pk, termino_pk):
    proyecto = _proyecto_del_lider(request, pk)
    termino = get_object_or_404(proyecto.glosario, pk=termino_pk)
    termino.delete()
    registrar(request.user, proyecto, 'glosario', f'Quitó «{termino.termino}» del glosario')
    return redirect(reverse('documentos:srs', args=[pk]) + '#glosario')
