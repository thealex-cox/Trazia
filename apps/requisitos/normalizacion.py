"""
Fase 4 · Normalización EARS con validación del analista (human-in-the-loop).

El sistema PROPONE (SugerenciaEars) y el analista DECIDE:
  - aceptar   -> el enunciado final es la sugerencia
  - editar    -> el enunciado final es el texto del analista
  - regenerar -> nueva sugerencia (opcionalmente con otro patrón)
  - rechazar  -> se descarta la sugerencia; el analista escribirá el suyo
  - descartar -> el enunciado no era un requisito (se borra y el fragmento pasa a ruido)

Un requisito está VALIDADO cuando tiene enunciado_final.
"""

import re

from django.db import transaction
from django.utils import timezone

from apps.catalogos.models import PatronEars
from apps.core.actividad import registrar
from apps.core.opciones import EstadoEjecucion
from apps.nlp import ears, proveedores

from .models import DecisionSugerencia, SugerenciaEars


def _datos(requisito):
    sub = requisito.subcaracteristica_calidad
    origen = ' '.join(requisito.fragmentos.values_list('texto', flat=True))
    return ears.DatosRequisito(
        tipo=requisito.tipo, subcaracteristica=sub.nombre if sub else '',
        actor=requisito.actor.nombre if requisito.actor else '',
        accion=requisito.accion, objeto=requisito.objeto, condicion=requisito.condicion,
        sistema_es_sujeto=bool(re.search(r'\bel sistema\b', origen, re.IGNORECASE)),
        texto_origen=origen,
        defectos=tuple(
            (d.tipo_defecto.nombre, d.termino, d.regla_lexica.accion_sugerida if d.regla_lexica else d.detalle)
            for d in requisito.defectos.filter(resuelto=False).select_related('tipo_defecto', 'regla_lexica')))


def generar_sugerencias(requisitos, modelo_lenguaje, patron=None):
    """
    Crea una SugerenciaEars pendiente por requisito con el modelo elegido
    (Claude o simulado; con Claude es UNA sola llamada para todos). Las
    sugerencias pendientes anteriores quedan rechazadas.
    """
    requisitos = list(requisitos)
    if not requisitos:
        return []
    catalogo = {p.nombre: p for p in PatronEars.objects.filter(activo=True)}
    items = [(_datos(r), patron.nombre if patron else None) for r in requisitos]
    propuestas = proveedores.proponer(items, modelo_lenguaje,
                                      {nombre: p.plantilla for nombre, p in catalogo.items()})
    creadas = []
    for requisito, propuesta in zip(requisitos, propuestas):
        requisito.sugerencias.filter(decision=DecisionSugerencia.PENDIENTE).update(
            decision=DecisionSugerencia.RECHAZADA, decidido_en=timezone.now())
        requisito.patron_ears = catalogo.get(propuesta.patron)
        requisito.save(update_fields=['patron_ears', 'actualizado_en'])
        creadas.append(SugerenciaEars.objects.create(
            requisito=requisito, modelo_lenguaje=modelo_lenguaje, texto=propuesta.texto))
    return creadas


def generar_sugerencia(requisito, modelo_lenguaje, patron=None):
    """Regenera la sugerencia de un solo requisito (botón «Regenerar»)."""
    return generar_sugerencias([requisito], modelo_lenguaje, patron)[0]


def sugerencia_vigente(requisito):
    """La sugerencia más reciente que aún espera decisión (o None)."""
    return requisito.sugerencias.filter(decision=DecisionSugerencia.PENDIENTE).first()


def _resolver_defectos(requisito):
    """Un defecto queda resuelto si su término ya no aparece en el enunciado final."""
    final = requisito.enunciado_final.lower()
    for defecto in requisito.defectos.all():
        resuelto = bool(final) and defecto.termino.lower() not in final
        if defecto.resuelto != resuelto:
            defecto.resuelto = resuelto
            defecto.save(update_fields=['resuelto'])


def _decidir(sugerencia, decision, usuario):
    sugerencia.decision = decision
    sugerencia.decidido_por = usuario
    sugerencia.decidido_en = timezone.now()
    sugerencia.save(update_fields=['decision', 'decidido_por', 'decidido_en'])


@transaction.atomic
def aceptar(requisito, usuario, sugerencia, patron=None):
    _decidir(sugerencia, DecisionSugerencia.ACEPTADA, usuario)
    requisito.enunciado_final = sugerencia.texto
    requisito.patron_ears = patron or requisito.patron_ears
    requisito.save()
    _resolver_defectos(requisito)
    registrar(usuario, requisito.proyecto, 'aceptar_ears', f'Aceptó la sugerencia EARS de {requisito.codigo}', requisito)
    actualizar_fase4(requisito.proyecto)


@transaction.atomic
def guardar_edicion(requisito, usuario, texto, patron=None):
    """Guarda el texto del analista. Devuelve False si no cambió nada (mismo texto y mismo patrón)."""
    texto = texto.strip()
    sin_cambios = (texto == requisito.enunciado_final
                   and (patron is None or patron.pk == requisito.patron_ears_id))
    if sin_cambios:
        return False
    sugerencia = sugerencia_vigente(requisito)
    if sugerencia:
        _decidir(sugerencia, DecisionSugerencia.EDITADA, usuario)
    requisito.enunciado_final = texto
    requisito.patron_ears = patron or requisito.patron_ears
    requisito.save()
    _resolver_defectos(requisito)
    registrar(usuario, requisito.proyecto, 'editar_ears', f'Editó el enunciado de {requisito.codigo}', requisito)
    actualizar_fase4(requisito.proyecto)
    return True


@transaction.atomic
def rechazar(requisito, usuario, sugerencia):
    _decidir(sugerencia, DecisionSugerencia.RECHAZADA, usuario)
    registrar(usuario, requisito.proyecto, 'rechazar_ears', f'Rechazó la sugerencia EARS de {requisito.codigo}', requisito)


@transaction.atomic
def descartar(requisito, usuario):
    """El enunciado no era un requisito: se elimina y sus fragmentos pasan a ser ruido."""
    proyecto, codigo = requisito.proyecto, requisito.codigo
    requisito.fragmentos.update(es_ruido=True)
    requisito.delete()
    registrar(usuario, proyecto, 'descartar_requisito', f'Descartó {codigo} (no es un requisito)')
    actualizar_fase4(proyecto)
    from apps.revision.flujo import actualizar_estado_proyecto  # import local: evita ciclo entre apps
    actualizar_estado_proyecto(proyecto)


def actualizar_fase4(proyecto):
    """
    Recalcula el avance de la fase 4 en cada ejecución del proyecto:
    'N de M validados' y, si están todos, la marca como completada.
    """
    from apps.proyectos.models import EjecucionFase  # import local: evita ciclo entre apps
    for fase in EjecucionFase.objects.filter(
            ejecucion_pipeline__proyecto=proyecto, fase_pipeline__numero=4,
            estado__in=[EstadoEjecucion.EN_CURSO, EstadoEjecucion.COMPLETADA]).select_related('ejecucion_pipeline'):
        requisitos = proyecto.requisitos.filter(fragmentos__ejecucion_pipeline=fase.ejecucion_pipeline).distinct()
        total = requisitos.count()
        validados = requisitos.exclude(enunciado_final='').count()
        fase.resumen_resultado = f'{validados} de {total} validados por el analista'
        if validados == total:
            fase.estado = EstadoEjecucion.COMPLETADA
            fase.finalizado_en = fase.finalizado_en or timezone.now()
        else:
            fase.estado = EstadoEjecucion.EN_CURSO
            fase.finalizado_en = None
        fase.save(update_fields=['resumen_resultado', 'estado', 'finalizado_en'])
