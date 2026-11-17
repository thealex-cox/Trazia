from django.contrib import messages
from django.db import transaction
from django.db.models import Count, ProtectedError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.core.actividad import registrar
from apps.core.modal import es_modal, guardado
from apps.portada.models import Diapositiva, PreguntaFrecuente
from apps.cuentas.roles import acceso
from apps.nlp import claude

from .mantenimiento import CATALOGOS
from .models import (
    CaracteristicaCalidad, FasePipeline, FuncionRevision, ModeloLenguaje, PatronEars, PlantillaSrs, ReglaLexica, SeccionSrs,
    TipoDefecto, TipoFuente,
)


@acceso('catalogos')
def index(request):
    return render(request, 'catalogos/index.html', {
        'plantillas': PatronEars.objects.annotate(usos=Count('requisitos')),
        # prefetch_related trae todas las subcaracterísticas en una sola consulta extra
        'taxonomia': CaracteristicaCalidad.objects.prefetch_related('subcaracteristicas'),
        'reglas': ReglaLexica.objects.select_related('tipo_defecto').annotate(usos=Count('defectos')),
        'tipos_defecto': TipoDefecto.objects.annotate(reglas_n=Count('reglas', distinct=True),
                                                      usos=Count('defectos', distinct=True)),
        'fases': FasePipeline.objects.all(),
        'modelos': ModeloLenguaje.objects.annotate(usos=Count('ejecuciones')),
        'clave_env': claude.disponible(),
        'tipos_fuente': TipoFuente.objects.annotate(usos=Count('fuentes')),
        'plantillas_srs': PlantillaSrs.objects.annotate(usos=Count('versiones')),
        'secciones': SeccionSrs.objects.all(),
        'funciones_revision': FuncionRevision.objects.prefetch_related('caracteristicas').annotate(
            usos=Count('miembros', distinct=True) + Count('dictamenes', distinct=True)),
        'diapositivas': Diapositiva.objects.all(),
        'preguntas': PreguntaFrecuente.objects.all(),
    })


def _catalogo(tipo):
    catalogo = CATALOGOS.get(tipo)
    if catalogo is None:
        raise Http404('Catálogo desconocido.')
    return catalogo


def _volver(catalogo):
    return redirect(reverse('catalogos:index') + '#' + catalogo.pestana)


@acceso('catalogos')
def formulario(request, tipo, pk=None):
    """Crear (sin pk) o editar (con pk) un registro de cualquier catálogo."""
    catalogo = _catalogo(tipo)
    instancia = get_object_or_404(catalogo.modelo, pk=pk) if pk else None
    if instancia is None and not catalogo.crear:
        raise Http404('Este catálogo no admite registros nuevos.')
    form = catalogo.formulario(request.POST if request.method == 'POST' else None,
                               request.FILES if request.method == 'POST' else None, instance=instancia,
                               initial={'caracteristica_calidad': request.GET.get('caracteristica')})
    if request.method == 'POST' and form.is_valid():
        registro = form.save()
        registrar(request.user, None, 'editar_catalogo' if instancia else 'crear_catalogo',
                  f'{"Editó" if instancia else "Creó"} {catalogo.titulo} «{registro}»')
        messages.success(request, f'{catalogo.titulo.capitalize()} «{registro}» guardado.')
        return guardado(request, _volver(catalogo))
    plantilla = 'catalogos/_modal.html' if es_modal(request) else 'catalogos/formulario.html'
    return render(request, plantilla, {
        'catalogo': catalogo, 'tipo': tipo, 'form': form, 'instancia': instancia})


@acceso('catalogos')
@require_POST
def eliminar(request, tipo, pk):
    catalogo = _catalogo(tipo)
    if not catalogo.eliminar:
        raise Http404('Este catálogo no admite eliminar.')
    instancia = get_object_or_404(catalogo.modelo, pk=pk)
    nombre = str(instancia)
    try:
        with transaction.atomic():
            instancia.delete()
            registrar(request.user, None, 'eliminar_catalogo', f'Eliminó {catalogo.titulo} «{nombre}»')
        messages.success(request, f'Se eliminó «{nombre}».')
    except ProtectedError:
        alternativa = ' Desactívalo en su lugar.' if catalogo.campo_activo else ''
        messages.error(request, f'«{nombre}» está en uso y no se puede eliminar.{alternativa}')
    return _volver(catalogo)


@acceso('catalogos')
@require_POST
def alternar(request, tipo, pk):
    """Activa o desactiva un registro (interruptor de las tablas)."""
    catalogo = _catalogo(tipo)
    if not catalogo.campo_activo:
        raise Http404('Este catálogo no se activa ni desactiva.')
    instancia = get_object_or_404(catalogo.modelo, pk=pk)
    activo = not getattr(instancia, catalogo.campo_activo)
    if isinstance(instancia, ModeloLenguaje) and activo and instancia.proveedor == 'OpenAI':
        messages.error(request, 'OpenAI todavía no está integrado: no se puede activar.')
        return _volver(catalogo)
    setattr(instancia, catalogo.campo_activo, activo)
    instancia.save(update_fields=[catalogo.campo_activo])
    registrar(request.user, None, 'activar_catalogo' if activo else 'desactivar_catalogo',
              f'{"Activó" if activo else "Desactivó"} {catalogo.titulo} «{instancia}»')
    messages.success(request, f'«{instancia}» {"activado" if activo else "desactivado"}.')
    return _volver(catalogo)
