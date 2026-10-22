"""
Flujo de aprobación de requisitos (máquina de estados).

    borrador ──enviar──► en_revision ──aprobar──► aprobado
                              │
                              └─observar──► observado ──(corregir, resolver, enviar)──► en_revision

Cada transición deja rastro: DictamenRequisito (decisión del revisor),
Observacion (comentario) y RegistroActividad (historial).
"""

from django.db import transaction
from django.utils import timezone

from apps.core.actividad import registrar
from apps.core.opciones import EstadoFlujo
from apps.nlp.ears import tiene_marcadores

from .models import DecisionDictamen, DictamenRequisito, EstadoObservacion, Observacion

ENVIABLES = (EstadoFlujo.BORRADOR, EstadoFlujo.OBSERVADO)


class TransicionInvalida(Exception):
    pass


def problemas_para_enviar(requisito):
    """Lista de lo que impide enviar el requisito a revisión (vacía si está listo)."""
    problemas = []
    if requisito.estado not in ENVIABLES:
        problemas.append(f'Está {requisito.get_estado_display().lower()}.')
        return problemas
    if not requisito.enunciado_final:
        problemas.append('Falta validar el enunciado EARS.')
    elif tiene_marcadores(requisito.enunciado_final):
        problemas.append('El enunciado tiene [marcadores] sin completar.')
    criterios = list(requisito.criterios.all())
    if not criterios:
        problemas.append('Necesita al menos un criterio de aceptación.')
    elif any(tiene_marcadores(f'{c.dado} {c.cuando} {c.entonces}') for c in criterios):
        problemas.append('Un criterio de aceptación tiene [marcadores] sin completar.')
    if requisito.modulo_id is None:
        problemas.append('Falta asignar el módulo.')
    if not requisito.prioridad:
        problemas.append('Falta la prioridad MoSCoW.')
    if requisito.observaciones.filter(estado=EstadoObservacion.ABIERTA).exists():
        problemas.append('Tiene observaciones abiertas: resuélvelas antes de reenviar.')
    return problemas


def actualizar_estado_proyecto(proyecto):
    """El estado del proyecto se deriva del de sus requisitos."""
    estados = set(proyecto.requisitos.values_list('estado', flat=True))
    if not estados:
        nuevo = EstadoFlujo.BORRADOR
    elif estados == {EstadoFlujo.APROBADO}:
        nuevo = EstadoFlujo.APROBADO
    elif EstadoFlujo.OBSERVADO in estados:
        nuevo = EstadoFlujo.OBSERVADO
    elif EstadoFlujo.EN_REVISION in estados:
        nuevo = EstadoFlujo.EN_REVISION
    else:
        nuevo = EstadoFlujo.BORRADOR
    if proyecto.estado != nuevo:
        proyecto.estado = nuevo
        proyecto.save(update_fields=['estado', 'actualizado_en'])


def _cambiar_estado(requisito, estado):
    requisito.estado = estado
    requisito.save(update_fields=['estado', 'actualizado_en'])


# --- Analista ---

@transaction.atomic
def enviar(requisitos, usuario):
    """
    Envía a revisión los requisitos que estén listos. Devuelve
    (enviados, omitidos) donde omitidos es {codigo: [problemas]}.
    """
    enviados, omitidos, proyectos = [], {}, set()
    for requisito in requisitos:
        problemas = problemas_para_enviar(requisito)
        if problemas:
            omitidos[requisito.codigo] = problemas
            continue
        reenvio = requisito.estado == EstadoFlujo.OBSERVADO
        _cambiar_estado(requisito, EstadoFlujo.EN_REVISION)
        registrar(usuario, requisito.proyecto, 'enviar_revision',
                  f'{"Reenvió" if reenvio else "Envió"} {requisito.codigo} a revisión', requisito)
        enviados.append(requisito)
        proyectos.add(requisito.proyecto)
    for proyecto in proyectos:
        actualizar_estado_proyecto(proyecto)
    return enviados, omitidos


@transaction.atomic
def resolver_observacion(observacion, usuario):
    if observacion.estado == EstadoObservacion.RESUELTA:
        return
    observacion.estado = EstadoObservacion.RESUELTA
    observacion.resuelta_por = usuario
    observacion.resuelta_en = timezone.now()
    observacion.save(update_fields=['estado', 'resuelta_por', 'resuelta_en'])
    requisito = observacion.requisito
    registrar(usuario, requisito.proyecto, 'resolver_observacion',
              f'Resolvió una observación de {requisito.codigo}', requisito)


# --- Revisor ---

def _exigir_en_revision(requisito):
    if requisito.estado != EstadoFlujo.EN_REVISION:
        raise TransicionInvalida(f'{requisito.codigo} no está en revisión.')


@transaction.atomic
def aprobar(requisito, revisor, comentario=''):
    _exigir_en_revision(requisito)
    DictamenRequisito.objects.create(requisito=requisito, revisor=revisor, decision=DecisionDictamen.APROBADO)
    if comentario.strip():
        Observacion.objects.create(requisito=requisito, autor=revisor, categoria='otro', texto=comentario.strip(),
                                   estado=EstadoObservacion.RESUELTA, resuelta_por=revisor,
                                   resuelta_en=timezone.now())
    _cambiar_estado(requisito, EstadoFlujo.APROBADO)
    registrar(revisor, requisito.proyecto, 'aprobar_requisito', f'Aprobó {requisito.codigo}', requisito)
    actualizar_estado_proyecto(requisito.proyecto)


@transaction.atomic
def observar(requisito, revisor, categoria, texto, solicitar_cambio=False):
    _exigir_en_revision(requisito)
    decision = DecisionDictamen.CAMBIO_SOLICITADO if solicitar_cambio else DecisionDictamen.OBSERVADO
    DictamenRequisito.objects.create(requisito=requisito, revisor=revisor, decision=decision)
    observacion = Observacion.objects.create(requisito=requisito, autor=revisor, categoria=categoria,
                                             texto=texto.strip())
    _cambiar_estado(requisito, EstadoFlujo.OBSERVADO)
    accion = 'Solicitó un cambio en' if solicitar_cambio else 'Observó'
    registrar(revisor, requisito.proyecto, 'observar_requisito', f'{accion} {requisito.codigo}', requisito)
    actualizar_estado_proyecto(requisito.proyecto)
    return observacion
