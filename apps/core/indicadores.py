"""
Indicadores de eficiencia y calidad del proceso de ingeniería de requisitos.

Sirven para evaluar el sistema (capítulo de resultados de la tesis): cuánto tarda un
requisito en aprobarse, cuántas rondas de revisión necesita, cuántos defectos se corrigen,
cuánto aceptan los analistas lo que propone la IA y cuánto tarda cada función en dictaminar.

    calcular(proyectos) -> dict con los indicadores (listo para la plantilla y para json_script)
    filas_por_requisito(proyectos) -> una fila por requisito, para exportar a CSV

Fuentes: Requisito (fechas, ronda), DictamenRequisito (aprobaciones), RegistroActividad
('enviar_revision': cuándo empieza cada ronda), Defecto, SugerenciaEars, Observacion y
EjecucionFase. Todo se calcula al vuelo: no se guarda nada.
"""

from collections import Counter, defaultdict
from statistics import mean, median

from django.db.models import F

from apps.core.models import RegistroActividad
from apps.core.opciones import EstadoEjecucion, EstadoFlujo


def _horas(delta):
    return delta.total_seconds() / 3600


def duracion(horas):
    """Texto legible para una duración en horas: '45 min', '6,5 h', '3,2 días'."""
    if horas is None:
        return '—'
    if horas < 1:
        return f'{round(horas * 60)} min'
    if horas < 48:
        return f'{horas:.1f} h'.replace('.', ',')
    return f'{horas / 24:.1f} días'.replace('.', ',')


def _resumen(valores):
    """Promedio, mediana y cantidad de una lista de horas (None si está vacía)."""
    if not valores:
        return {'n': 0, 'promedio': None, 'mediana': None,
                'promedio_texto': '—', 'mediana_texto': '—'}
    p, m = mean(valores), median(valores)
    return {'n': len(valores), 'promedio': round(p, 2), 'mediana': round(m, 2),
            'promedio_texto': duracion(p), 'mediana_texto': duracion(m)}


def _porcentaje(parte, total):
    return round(parte * 100 / total) if total else None


def _trayectorias(requisitos):
    """
    Para cada requisito: envíos a revisión (en orden), fecha de aprobación final y dictámenes.
    La ronda N empieza con el N-ésimo envío.
    """
    from apps.revision.models import DecisionDictamen, DictamenRequisito

    envios = defaultdict(list)
    for requisito_id, fecha in (RegistroActividad.objects.filter(accion='enviar_revision', requisito__in=requisitos)
                                .order_by('creado_en').values_list('requisito_id', 'creado_en')):
        envios[requisito_id].append(fecha)
    dictamenes = defaultdict(list)
    for d in (DictamenRequisito.objects.filter(requisito__in=requisitos)
              .select_related('funcion_revision').order_by('creado_en')):
        dictamenes[d.requisito_id].append(d)

    resultado = {}
    for r in requisitos:
        aprobado_en = None
        if r.estado == EstadoFlujo.APROBADO:
            finales = [d.creado_en for d in dictamenes[r.pk]
                       if d.ronda == r.ronda_revision and d.decision == DecisionDictamen.APROBADO]
            aprobado_en = max(finales) if finales else None
        resultado[r.pk] = {'envios': envios[r.pk], 'aprobado_en': aprobado_en, 'dictamenes': dictamenes[r.pk]}
    return resultado


def calcular(proyectos):
    from apps.proyectos.models import EjecucionFase
    from apps.requisitos.models import DecisionSugerencia, Defecto, Requisito, SugerenciaEars
    from apps.revision.models import CategoriaObservacion, DecisionDictamen, EstadoObservacion, Observacion

    requisitos = list(Requisito.objects.filter(proyecto__in=proyectos)
                      .prefetch_related('criterios', 'fragmentos'))
    total = len(requisitos)
    trayectorias = _trayectorias(requisitos)
    aprobados = [r for r in requisitos if r.estado == EstadoFlujo.APROBADO]

    # --- Tiempos del ciclo de vida ---
    ciclo, en_revision = [], []
    for r in aprobados:
        t = trayectorias[r.pk]
        if t['aprobado_en']:
            ciclo.append(_horas(t['aprobado_en'] - r.creado_en))
            if t['envios']:
                en_revision.append(_horas(t['aprobado_en'] - t['envios'][0]))

    # --- Rondas de revisión ---
    rondas = [r.ronda_revision for r in aprobados if r.ronda_revision]
    reparto_rondas = Counter(rondas)
    primera_ronda = reparto_rondas.get(1, 0)

    # --- Tiempo de dictamen por función: desde que empezó la ronda hasta la decisión ---
    por_funcion = defaultdict(list)
    decisiones_funcion = defaultdict(Counter)
    for t in trayectorias.values():
        for d in t['dictamenes']:
            nombre = d.funcion_revision.nombre if d.funcion_revision else 'Revisor general'
            decisiones_funcion[nombre][d.decision] += 1
            if 1 <= d.ronda <= len(t['envios']):
                por_funcion[nombre].append(_horas(d.creado_en - t['envios'][d.ronda - 1]))
    funciones = []
    for nombre in sorted(set(por_funcion) | set(decisiones_funcion)):
        decisiones = decisiones_funcion[nombre]
        dictados = sum(decisiones.values())
        funciones.append({
            'nombre': nombre, 'dictamenes': dictados, **_resumen(por_funcion[nombre]),
            'aprobacion': _porcentaje(decisiones[DecisionDictamen.APROBADO], dictados),
        })

    # --- Defectos (fase 3) ---
    defectos = Defecto.objects.filter(requisito__in=requisitos).select_related('tipo_defecto')
    por_tipo = defaultdict(lambda: {'detectados': 0, 'resueltos': 0})
    for d in defectos:
        fila = por_tipo[d.tipo_defecto.nombre]
        fila['detectados'] += 1
        fila['resueltos'] += d.resuelto
    detectados = sum(f['detectados'] for f in por_tipo.values())
    resueltos = sum(f['resueltos'] for f in por_tipo.values())
    tipos_defecto = [{'nombre': n, **f, 'correccion': _porcentaje(f['resueltos'], f['detectados'])}
                     for n, f in sorted(por_tipo.items(), key=lambda x: -x[1]['detectados'])]

    # --- Sugerencias EARS (fase 4, human-in-the-loop) por modelo de lenguaje ---
    por_modelo = defaultdict(Counter)
    for modelo, decision in (SugerenciaEars.objects.filter(requisito__in=requisitos)
                             .exclude(decision=DecisionSugerencia.PENDIENTE)
                             .values_list('modelo_lenguaje__nombre', 'decision')):
        por_modelo[modelo][decision] += 1
    modelos = []
    for nombre, c in sorted(por_modelo.items()):
        n = sum(c.values())
        modelos.append({'nombre': nombre, 'decididas': n,
                        'aceptadas': _porcentaje(c[DecisionSugerencia.ACEPTADA], n),
                        'editadas': _porcentaje(c[DecisionSugerencia.EDITADA], n),
                        'rechazadas': _porcentaje(c[DecisionSugerencia.RECHAZADA], n)})

    # --- Observaciones de los revisores ---
    # El comentario opcional al aprobar se guarda como observación ya resuelta por su autor: no cuenta
    observaciones = list(Observacion.objects.filter(requisito__in=requisitos)
                         .exclude(categoria='otro', estado=EstadoObservacion.RESUELTA, resuelta_por=F('autor')))
    categorias = Counter(o.categoria for o in observaciones)
    resolucion = [_horas(o.resuelta_en - o.creado_en) for o in observaciones if o.resuelta_en]
    revisados = sum(1 for r in requisitos if r.ronda_revision)

    # --- Rendimiento del pipeline (fases automáticas 1 a 3) ---
    fases = []
    for numero, nombre, ms in (EjecucionFase.objects.filter(ejecucion_pipeline__proyecto__in=proyectos,
                                                           estado=EstadoEjecucion.COMPLETADA,
                                                           duracion_ms__isnull=False,
                                                           fase_pipeline__numero__lte=3)
                               .values_list('fase_pipeline__numero', 'fase_pipeline__nombre', 'duracion_ms')):
        fases.append((numero, nombre, ms))
    por_fase = defaultdict(list)
    for numero, nombre, ms in fases:
        por_fase[(numero, nombre)].append(ms)
    pipeline = [{'numero': n, 'nombre': nombre, 'ejecuciones': len(v), 'promedio_ms': round(mean(v))}
                for (n, nombre), v in sorted(por_fase.items())]

    # --- Completitud de la especificación ---
    validados = sum(1 for r in requisitos if r.enunciado_final)
    con_criterios = sum(1 for r in requisitos if r.criterios.all())
    trazados = sum(1 for r in requisitos if r.fragmentos.all())

    return {
        'total_requisitos': total,
        'aprobados': len(aprobados),
        'ciclo': _resumen(ciclo),
        'en_revision': _resumen(en_revision),
        'rondas': {
            'promedio': round(mean(rondas), 2) if rondas else None,
            'primera_ronda': _porcentaje(primera_ronda, len(rondas)),
            'reparto': {'labels': [f'{n} ronda{"s" if n > 1 else ""}' for n in sorted(reparto_rondas)],
                        'datos': [reparto_rondas[n] for n in sorted(reparto_rondas)]},
        },
        'funciones': funciones,
        'defectos': {'detectados': detectados, 'resueltos': resueltos,
                     'correccion': _porcentaje(resueltos, detectados),
                     'por_requisito': round(detectados / total, 2) if total else None,
                     'tipos': tipos_defecto},
        'modelos': modelos,
        'observaciones': {
            'total': len(observaciones),
            'resolucion': _resumen(resolucion),
            'por_requisito_revisado': round(len(observaciones) / revisados, 2) if revisados else None,
            'categorias': {'labels': [e for v, e in CategoriaObservacion.choices if categorias[v]],
                           'datos': [categorias[v] for v, _ in CategoriaObservacion.choices if categorias[v]]},
        },
        'pipeline': pipeline,
        'completitud': {
            'validados': _porcentaje(validados, total),
            'con_criterios': _porcentaje(con_criterios, total),
            'trazados': _porcentaje(trazados, total),
        },
    }


COLUMNAS_CSV = ['proyecto', 'codigo', 'tipo', 'prioridad', 'modulo', 'estado', 'rondas_revision',
                'creado_en', 'primer_envio', 'aprobado_en', 'horas_hasta_aprobacion', 'horas_en_revision',
                'defectos_detectados', 'defectos_resueltos', 'observaciones', 'decision_sugerencia_ears',
                'modelo_sugerencia', 'criterios', 'versiones']


def filas_por_requisito(proyectos):
    """Una fila por requisito con sus datos de proceso (para análisis estadístico fuera de Trazia)."""
    from django.db.models import Count, Q

    from apps.requisitos.models import DecisionSugerencia, Requisito

    requisitos = list(Requisito.objects.filter(proyecto__in=proyectos)
                      .select_related('proyecto', 'modulo')
                      .annotate(n_defectos=Count('defectos', distinct=True),
                                n_resueltos=Count('defectos', filter=Q(defectos__resuelto=True), distinct=True),
                                n_observaciones=Count('observaciones', distinct=True),
                                n_criterios=Count('criterios', distinct=True),
                                n_versiones=Count('versiones', distinct=True))
                      .prefetch_related('sugerencias__modelo_lenguaje')
                      .order_by('proyecto__codigo', 'codigo'))
    trayectorias = _trayectorias(requisitos)
    for r in requisitos:
        t = trayectorias[r.pk]
        decidida = next((s for s in sorted(r.sugerencias.all(), key=lambda s: s.creado_en, reverse=True)
                         if s.decision != DecisionSugerencia.PENDIENTE), None)
        primer_envio = t['envios'][0] if t['envios'] else None
        aprobado_en = t['aprobado_en']
        yield [
            r.proyecto.codigo, r.codigo, r.get_tipo_display(), r.get_prioridad_display() if r.prioridad else '',
            r.modulo.nombre if r.modulo else '', r.get_estado_display(), r.ronda_revision,
            r.creado_en.isoformat(timespec='minutes'),
            primer_envio.isoformat(timespec='minutes') if primer_envio else '',
            aprobado_en.isoformat(timespec='minutes') if aprobado_en else '',
            f'{_horas(aprobado_en - r.creado_en):.2f}' if aprobado_en else '',
            f'{_horas(aprobado_en - primer_envio):.2f}' if aprobado_en and primer_envio else '',
            r.n_defectos, r.n_resueltos, r.n_observaciones,
            decidida.get_decision_display() if decidida else '', str(decidida.modelo_lenguaje) if decidida else '',
            r.n_criterios, r.n_versiones,
        ]
