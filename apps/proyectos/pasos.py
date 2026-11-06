"""
Guía de «siguiente paso» de un proyecto.

Calcula en qué punto del flujo está el proyecto (cargar texto → procesar →
validar → enviar → aprobación → SRS) para que el usuario nuevo sepa qué hacer.
"""
from django.urls import reverse

from apps.core.opciones import EstadoFlujo


def _paso(titulo, hecho):
    return {'titulo': titulo, 'hecho': hecho, 'actual': False}


def _primero_sin_validar(requisitos, pk):
    primero = requisitos.filter(enunciado_final='').order_by('codigo').first()
    return reverse('requisitos:detalle', args=[pk, primero.codigo]) if primero else None


def guia(proyecto):
    """
    Devuelve {'pasos': [...], 'actual': {...} | None}.
    `actual` trae el texto y el botón del paso en curso; es None si todo terminó.
    """
    pk = proyecto.pk
    fuentes = proyecto.fuentes.all()
    sin_procesar = fuentes.filter(ejecuciones__isnull=True).count()
    requisitos = proyecto.requisitos.all()
    total = requisitos.count()
    sin_validar = requisitos.filter(enunciado_final='').count()
    por_enviar = requisitos.filter(estado__in=[EstadoFlujo.BORRADOR, EstadoFlujo.OBSERVADO]).count()
    en_revision = requisitos.filter(estado=EstadoFlujo.EN_REVISION).count()
    srs_final = proyecto.versiones_srs.filter(es_borrador=False).exists()

    pasos = [
        _paso('Cargar texto', fuentes.exists()),
        _paso('Procesar', total > 0 and not sin_procesar),
        _paso('Validar redacción', total > 0 and not sin_validar),
        _paso('Enviar a revisión', total > 0 and not por_enviar),
        _paso('Aprobación', total > 0 and not por_enviar and not en_revision),
        _paso('Documento SRS', srs_final),
    ]

    lista = reverse('requisitos:lista', args=[pk])
    textos = [
        {'paso': 'ingesta', 'texto': 'Empieza cargando lo que dijo el cliente: una minuta, notas o una entrevista.',
         'boton': 'Cargar texto', 'url': reverse('proyectos:ingesta', args=[pk])},
        {'paso': 'pipeline',
         'texto': (f'Tienes {sin_procesar} texto{"s" if sin_procesar != 1 else ""} sin procesar. '
                   'El sistema los convertirá en requisitos.') if sin_procesar else
                  'Procesa el texto para que el sistema proponga los requisitos.',
         'boton': 'Procesar textos', 'url': reverse('proyectos:pipeline', args=[pk])},
        {'paso': 'requisitos',
         'texto': f'Revisa la redacción propuesta: quedan {sin_validar} requisito{"s" if sin_validar != 1 else ""} '
                  'por aceptar o corregir.',
         'boton': 'Validar el siguiente', 'url': _primero_sin_validar(requisitos, pk)},
        {'paso': 'requisitos',
         'texto': f'Hay {por_enviar} requisito{"s" if por_enviar != 1 else ""} sin enviar o con observaciones. '
                  'Complétalos (módulo, prioridad y criterios) y envíalos al revisor.',
         'boton': 'Ver requisitos por enviar', 'url': lista},
        {'paso': 'requisitos',
         'texto': f'El revisor tiene {en_revision} requisito{"s" if en_revision != 1 else ""} por revisar. '
                  'Te avisaremos en la campanita cuando los apruebe u observe.',
         'boton': 'Ver en revisión', 'url': f'{lista}?estado={EstadoFlujo.EN_REVISION}'},
        {'paso': 'srs', 'texto': 'Todo está aprobado. Genera el documento SRS final en PDF y Word.',
         'boton': 'Generar documento', 'url': reverse('documentos:srs', args=[pk])},
    ]
    if por_enviar:
        textos[3]['url'] = f'{lista}?estado={EstadoFlujo.BORRADOR}' if requisitos.filter(
            estado=EstadoFlujo.BORRADOR).exists() else f'{lista}?estado={EstadoFlujo.OBSERVADO}'

    for i, paso in enumerate(pasos):
        if not paso['hecho']:
            paso['actual'] = True
            return {'pasos': pasos, 'actual': {'numero': i + 1, **textos[i]}}
    return {'pasos': pasos, 'actual': None}
