"""
Fase 5 · Organización modular: aplica las reglas de apps/nlp/organizacion.py
y guarda módulo, prioridad MoSCoW y criterios Given-When-Then.

Principio: SOLO SE COMPLETA LO QUE ESTÁ VACÍO. Si el analista ya eligió un
módulo, una prioridad o escribió criterios, se respetan.
"""

import time
from collections import Counter

from django.db import transaction
from django.utils import timezone

from apps.core.actividad import registrar
from apps.core.opciones import EstadoEjecucion, EstadoFlujo
from apps.nlp import organizacion as reglas

from . import historial
from .models import CriterioAceptacion, Prioridad

EDITABLES = (EstadoFlujo.BORRADOR, EstadoFlujo.OBSERVADO)



def _que_cambio(cambios):
    nombres = {'modulo': 'módulo', 'prioridad': 'prioridad', 'criterio': 'criterio de aceptación'}
    partes = [nombres[c] for c in cambios]
    return ', '.join(partes[:-1]) + (' y ' if len(partes) > 1 else '') + partes[-1]

def pendientes_de_validar(proyecto):
    return proyecto.requisitos.filter(enunciado_final='', estado__in=EDITABLES).count()


def puede_organizar(proyecto):
    """Requiere requisitos y que todos tengan su enunciado EARS validado (fase 4 completa)."""
    return proyecto.requisitos.exists() and pendientes_de_validar(proyecto) == 0


@transaction.atomic
def ejecutar_fase5(proyecto, usuario):
    from apps.proyectos.models import EjecucionFase, Modulo  # import local: evita ciclo entre apps

    inicio = time.perf_counter()
    requisitos = proyecto.requisitos.filter(estado__in=EDITABLES).select_related(
        'actor', 'modulo', 'subcaracteristica_calidad__caracteristica_calidad').prefetch_related('fragmentos')
    modulos_asignados, prioridades, criterios_nuevos = 0, Counter(), 0

    for r in requisitos:
        sub = r.subcaracteristica_calidad
        caracteristica = sub.caracteristica_calidad.nombre if sub else ''
        actor = r.actor.nombre if r.actor else ''
        origen = ' '.join(f.texto for f in r.fragmentos.all())
        cambios = []

        if r.modulo is None:
            nombre = reglas.modulo_para(r.tipo, caracteristica, r.accion, r.objeto, r.enunciado_final)
            r.modulo, _ = Modulo.objects.get_or_create(proyecto=proyecto, nombre=nombre)
            cambios.append('modulo')
            modulos_asignados += 1

        if not r.prioridad:
            r.prioridad = reglas.prioridad_para(origen, r.tipo).valor
            cambios.append('prioridad')
        prioridades[r.prioridad] += 1

        if cambios:
            r.save(update_fields=cambios + ['actualizado_en'])

        if not r.criterios.exists():
            c = reglas.criterio_para(r.tipo, sub.nombre if sub else '', actor, r.accion, r.objeto,
                                     r.condicion, r.enunciado_final)
            CriterioAceptacion.objects.create(requisito=r, orden=1, dado=c.dado, cuando=c.cuando,
                                              entonces=c.entonces)
            criterios_nuevos += 1
            cambios.append('criterio')

        if cambios:
            historial.capturar(r, usuario, 'organizar_requisitos',
                               f'Organización modular (fase 5): {_que_cambio(cambios)} de {r.codigo}')

    etiquetas = dict(Prioridad.choices)
    reparto = ', '.join(f'{prioridades[v]} {etiquetas[v]}' for v in ('must', 'should', 'could', 'wont') if prioridades[v])
    resumen = (f'{proyecto.modulos.count()} módulos · {reparto or "sin prioridades"} · '
               f'{criterios_nuevos} criterios generados')

    # Se marca completada en las ejecuciones cuya fase 4 ya terminó
    duracion = round((time.perf_counter() - inicio) * 1000)
    ahora = timezone.now()
    EjecucionFase.objects.filter(
        ejecucion_pipeline__proyecto=proyecto, fase_pipeline__numero=5,
        ejecucion_pipeline__fases__fase_pipeline__numero=4,
        ejecucion_pipeline__fases__estado=EstadoEjecucion.COMPLETADA,
    ).update(estado=EstadoEjecucion.COMPLETADA, duracion_ms=duracion, resumen_resultado=resumen[:255],
             iniciado_en=ahora, finalizado_en=ahora)

    registrar(usuario, proyecto, 'organizar_requisitos', f'Ejecutó la organización modular: {resumen}')
    return {'resumen': resumen, 'modulos_asignados': modulos_asignados, 'criterios': criterios_nuevos}


# --- Criterios de aceptación (edición manual) ---

def siguiente_orden(requisito):
    ultimo = requisito.criterios.order_by('-orden').values_list('orden', flat=True).first()
    return (ultimo or 0) + 1


# --- Criterios sugeridos (botón «Sugerir con IA» del detalle) ---

def modelo_para_criterios():
    """Para las sugerencias del detalle (criterios, módulo y prioridad): Claude si hay clave y está activo en el catálogo; si no, el modelo simulado (reglas)."""
    from apps.catalogos.models import ModeloLenguaje
    from apps.nlp import claude, proveedores
    modelos = list(ModeloLenguaje.objects.filter(activo=True))
    preferido = next((m for m in modelos if proveedores.es_claude(m) and claude.disponible(m.clave())), None)
    if preferido:
        return preferido
    return next((m for m in modelos if m.identificador_api == proveedores.SIMULADO), None)


def sugerir_criterios(requisito, modelo_lenguaje):
    """
    Propuestas Given-When-Then para el requisito; NO se guardan: el analista
    revisa cada una y agrega las que quiera. Devuelve una lista de dicts.
    """
    from apps.nlp import proveedores
    from .normalizacion import _datos
    existentes = list(requisito.criterios.values_list('dado', 'cuando', 'entonces'))
    criterios = proveedores.sugerir_criterios(requisito.enunciado_final, _datos(requisito), existentes,
                                              modelo_lenguaje)
    repetidos = {tuple(t.strip().lower() for t in e) for e in existentes}
    return [{'dado': c.dado, 'cuando': c.cuando, 'entonces': c.entonces} for c in criterios
            if (c.dado.strip().lower(), c.cuando.strip().lower(), c.entonces.strip().lower()) not in repetidos]


def sugerir_organizacion(requisito, modelo_lenguaje):
    """
    Módulo, prioridad y atributos de ISO 29148 (razón, riesgo, dificultad, dependencias) propuestos
    para UN requisito. No se guardan: rellenan el formulario y el analista decide con «Guardar atributos».
    """
    from apps.nlp import proveedores
    from .normalizacion import _datos
    sub = requisito.subcaracteristica_calidad
    modulos = list(requisito.proyecto.modulos.values_list('nombre', flat=True))
    otros = [(codigo, enunciado) for codigo, enunciado in
             requisito.proyecto.requisitos.exclude(pk=requisito.pk).exclude(enunciado_final='')
             .order_by('codigo').values_list('codigo', 'enunciado_final')]
    sugerencia = proveedores.sugerir_organizacion(
        requisito.enunciado_final, _datos(requisito), sub.caracteristica_calidad.nombre if sub else '',
        modulos, modelo_lenguaje, otros_requisitos=otros)
    return {**sugerencia, 'modulo_nuevo': sugerencia['modulo'] not in modulos, 'modelo': str(modelo_lenguaje),
            'con_atributos_iso': 'riesgo' in sugerencia}
