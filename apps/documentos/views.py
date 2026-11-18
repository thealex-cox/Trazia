from collections import Counter

from django.contrib import messages
from django.contrib.auth.decorators import login_not_required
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

from . import certificado, firmas, srs, versiones
from .models import FormatoExportacion, VersionSrs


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
    lista_versiones = list(proyecto.versiones_srs.select_related('generado_por', 'aprobado_por', 'plantilla_srs')
                           .prefetch_related('exportaciones'))
    for v in lista_versiones:  # bloque de firmas de cada versión y lo que puede firmar este usuario
        v.puestos = firmas.puestos(v) if not v.es_borrador else []
        v.mi_puesto, v.motivo = firmas.puesto_de(v, request.user, v.puestos) if v.puestos else (None, '')
        v.completa = bool(v.puestos) and firmas.completa(v, v.puestos)
        v.puedo_certificar = v.completa and any(
            p.firma and p.firma.usuario_id == request.user.pk and not p.certificado for p in v.puestos)
    return render(request, 'documentos/srs.html', {
        'certificado_disponible': certificado.disponible(),
        'proyecto': proyecto,
        'documento': documento,
        'plantillas': PlantillaSrs.objects.filter(activa=True),
        'plantilla': plantilla,
        'todas_secciones': SeccionSrs.objects.all(),
        'elegidas': [s.numero for s in secciones],
        'resumida': list(versiones.SECCIONES_RESUMIDA),
        'siguiente_numero': versiones.siguiente_numero(proyecto),
        'versiones': lista_versiones,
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
    extension = 'pdf' if formato == FormatoExportacion.FIRMADO else formato
    sufijo = '_firmado' if formato == FormatoExportacion.FIRMADO else ''
    nombre = f'{proyecto.codigo}_SRS_v{version.numero_version}{sufijo}.{extension}'
    return FileResponse(exportacion.archivo.open('rb'), as_attachment=True, filename=nombre)


def _ip(request):
    return request.META.get('REMOTE_ADDR') or None


def _url_verificacion(request, version):
    if not version.codigo_verificacion:
        return ''
    return request.build_absolute_uri(reverse('documentos:verificar', args=[version.codigo_verificacion]))


@acceso('srs')
@require_POST
def firmar(request, pk, version_pk):
    """Firma electrónica: la persona confirma su contraseña y firma el puesto que le toca."""
    proyecto = obtener_proyecto(request, pk)
    version = get_object_or_404(proyecto.versiones_srs, pk=version_pk)
    try:
        firma = firmas.firmar(version, request.user, request.POST.get('clave', ''), _ip(request),
                              _url_verificacion(request, version))
        mensaje = f'Firmaste la versión {version.numero_version} del SRS como «{firma.get_tipo_display()}».'
        if firmas.completa(version):
            mensaje += ' El documento ya tiene todas las firmas: descarga el PDF firmado.'
        messages.success(request, mensaje)
    except (firmas.ErrorFirma, versiones.ErrorVersion) as error:
        messages.error(request, str(error))
    return redirect(reverse('documentos:srs', args=[pk]) + '#versiones')


@acceso('srs')
@require_POST
def firmar_certificado(request, pk, version_pk):
    """Firma digital del PDF firmado con el certificado .p12 de la persona (no se guarda)."""
    proyecto = obtener_proyecto(request, pk)
    version = get_object_or_404(proyecto.versiones_srs, pk=version_pk)
    try:
        certificado.firmar_con_certificado(version, request.user, request.FILES.get('certificado'),
                                           request.POST.get('clave_certificado', ''), _ip(request))
        messages.success(request, f'Agregaste tu firma digital con certificado al PDF de la versión '
                                  f'{version.numero_version}.')
    except firmas.ErrorFirma as error:
        messages.error(request, str(error))
    return redirect(reverse('documentos:srs', args=[pk]) + '#versiones')


@login_not_required
def verificar(request, codigo=None):
    """
    Página pública (la abre el QR del PDF firmado): muestra a quién pertenece el
    documento y sus firmas, y permite comprobar si un PDF es el original.
    """
    codigo = (codigo or request.GET.get('codigo', '')).strip().upper()
    version = (VersionSrs.objects.select_related('proyecto__cliente').filter(codigo_verificacion=codigo).first()
               if codigo else None)
    resultado = None
    if version and request.method == 'POST' and request.FILES.get('pdf'):
        archivo = request.FILES['pdf']
        if archivo.size > 30 * 1024 * 1024:
            resultado = ('danger', 'El archivo es demasiado grande.')
        else:
            recibido = firmas.huella(archivo.read())
            firmado = version.exportaciones.filter(formato=FormatoExportacion.FIRMADO).first()
            huella_firmado = ''
            if firmado:
                with firmado.archivo.open('rb') as f:
                    huella_firmado = firmas.huella(f.read())
            if recibido == version.hash_pdf:
                resultado = ('success', 'Coincide: es el PDF original de esta versión, el que se firmó.')
            elif recibido == huella_firmado:
                resultado = ('success', 'Coincide: es el PDF firmado de esta versión, sin alteraciones.')
            else:
                resultado = ('danger', 'No coincide: este archivo no es el documento firmado o fue modificado.')
    return render(request, 'documentos/verificar.html', {
        'codigo': codigo,
        'version': version,
        'puestos': firmas.puestos(version) if version else [],
        'resultado': resultado,
    })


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
