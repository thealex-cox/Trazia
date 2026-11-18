"""
Versiones del SRS. Al generar una versión se guardan los archivos DOCX y PDF
(Exportacion): son la "foto" del documento en ese momento, aunque los
requisitos cambien después.
"""

import re

from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

from apps.catalogos.models import SeccionSrs
from apps.core.actividad import registrar
from apps.core.opciones import EstadoEjecucion

from . import exportar, firmas, srs
from .models import Exportacion, FormatoExportacion, VersionSrs

SECCIONES_RESUMIDA = (srs.INTRODUCCION, srs.REQUISITOS)


class ErrorVersion(Exception):
    pass


def secciones_por_defecto(plantilla):
    """La plantilla «Resumida» trae introducción y requisitos; la completa, todas."""
    secciones = SeccionSrs.objects.all()
    if plantilla and 'resumida' in plantilla.nombre.lower():
        secciones = secciones.filter(numero__in=SECCIONES_RESUMIDA)
    return list(secciones)


def siguiente_numero(proyecto):
    """1.0 la primera vez; luego sube el número menor: 1.0 -> 1.1 -> 1.2."""
    numeros = []
    for valor in proyecto.versiones_srs.values_list('numero_version', flat=True):
        m = re.fullmatch(r'(\d+)\.(\d+)', valor)
        if m:
            numeros.append((int(m.group(1)), int(m.group(2))))
    if not numeros:
        return '1.0'
    mayor, menor = max(numeros)
    return f'{mayor}.{menor + 1}'


@transaction.atomic
def generar(proyecto, usuario, plantilla, secciones, numero):
    if not re.fullmatch(r'\d+\.\d+', numero or ''):
        raise ErrorVersion('La versión debe tener el formato número.número (p. ej. 1.0).')
    if proyecto.versiones_srs.filter(numero_version=numero).exists():
        raise ErrorVersion(f'Ya existe la versión {numero}.')
    if not secciones:
        raise ErrorVersion('Selecciona al menos una sección.')
    if not proyecto.requisitos.exists():
        raise ErrorVersion('El proyecto no tiene requisitos todavía.')

    autor = usuario.get_full_name() or usuario.username
    documento = srs.armar(proyecto, secciones, version=numero, autor=autor)
    version = VersionSrs.objects.create(
        proyecto=proyecto, plantilla_srs=plantilla, numero_version=numero,
        es_borrador=documento.es_borrador, generado_por=usuario, codigo_verificacion=firmas.nuevo_codigo())
    version.secciones.set(secciones)
    version.requisitos.set(proyecto.requisitos.all())
    # Bloque de firmas con los puestos pendientes; el contenido se guarda para el PDF firmado
    documento.firmas = firmas.filas_de_firma(firmas.puestos(version))

    nombre = f'{proyecto.codigo}_SRS_v{numero}'
    for formato, funcion in ((FormatoExportacion.DOCX, exportar.exportar_docx),
                             (FormatoExportacion.PDF, exportar.exportar_pdf)):
        contenido = funcion(documento)
        exportacion = Exportacion(version_srs=version, formato=formato, exportado_por=usuario)
        exportacion.archivo.save(f'{nombre}.{formato}', ContentFile(contenido), save=False)
        exportacion.save()
        if formato == FormatoExportacion.PDF:
            version.hash_pdf = firmas.huella(contenido)
    version.contenido = srs.a_dict(documento)
    version.save(update_fields=['hash_pdf', 'contenido'])

    _cerrar_fase6(proyecto, version)
    if proyecto.fecha_cierre:
        # Una versión nueva significa que se sigue trabajando: el proyecto se reabre
        proyecto.fecha_cierre = None
        proyecto.save(update_fields=['fecha_cierre'])
    tipo = 'borrador' if version.es_borrador else 'definitiva'
    registrar(usuario, proyecto, 'generar_srs', f'Generó la versión {numero} del SRS ({tipo})')
    return version


def _cerrar_fase6(proyecto, version):
    """Fase 6 completada (y la ejecución terminada) donde la fase 5 ya lo estaba."""
    from apps.proyectos.models import EjecucionFase  # import local: evita ciclo entre apps
    ahora = timezone.now()
    resumen = f'Versión {version.numero_version}{" (borrador)" if version.es_borrador else ""} · ' \
              f'{version.requisitos.count()} requisitos · DOCX y PDF'
    fases = EjecucionFase.objects.filter(
        ejecucion_pipeline__proyecto=proyecto, fase_pipeline__numero=6,
        ejecucion_pipeline__fases__fase_pipeline__numero=5,
        ejecucion_pipeline__fases__estado=EstadoEjecucion.COMPLETADA).select_related('ejecucion_pipeline')
    for fase in fases:
        fase.estado = EstadoEjecucion.COMPLETADA
        fase.resumen_resultado = resumen[:255]
        fase.iniciado_en = fase.iniciado_en or ahora
        fase.finalizado_en = ahora
        fase.save()
        ejecucion = fase.ejecucion_pipeline
        ejecucion.estado = EstadoEjecucion.COMPLETADA
        ejecucion.finalizado_en = ahora
        ejecucion.save(update_fields=['estado', 'finalizado_en'])


@transaction.atomic
def aprobar(version, usuario):
    if version.es_borrador:
        raise ErrorVersion('Una versión borrador no se puede aprobar: todos los requisitos deben estar aprobados.')
    if version.aprobado_por_id:
        raise ErrorVersion(f'La versión {version.numero_version} ya está aprobada.')
    version.aprobado_por = usuario
    version.aprobado_en = timezone.now()
    version.save(update_fields=['aprobado_por', 'aprobado_en'])
    # Solo la versión más reciente cierra el proyecto (aprobar una anterior no lo da por terminado)
    proyecto = version.proyecto
    if not proyecto.versiones_srs.filter(generado_en__gt=version.generado_en).exists():
        proyecto.fecha_cierre = timezone.localdate(version.aprobado_en)
        proyecto.save(update_fields=['fecha_cierre'])
    registrar(usuario, version.proyecto, 'aprobar_srs', f'Aprobó la versión {version.numero_version} del SRS')
