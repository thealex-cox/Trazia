"""
Métricas del panel principal, calculadas sobre los proyectos que el usuario
puede ver. Devuelve un diccionario listo para json_script (gráficos Chart.js).
"""

from django.db.models import Count

from apps.catalogos.models import CaracteristicaCalidad, TipoDefecto
from apps.core.opciones import EstadoFlujo
from apps.requisitos.models import DecisionSugerencia, Defecto, Requisito, SugerenciaEars


def calcular(proyectos):
    requisitos = Requisito.objects.filter(proyecto__in=proyectos)
    total = requisitos.count()
    aprobados = requisitos.filter(estado=EstadoFlujo.APROBADO).count()
    abiertos = Defecto.objects.filter(requisito__in=requisitos, resuelto=False)

    # Requisitos por estado (en el orden del flujo)
    por_estado = dict(requisitos.order_by().values_list('estado').annotate(n=Count('pk')))

    # Requisitos por característica ISO/IEC 25010 (funcionales sin subcaracterística = Adecuación funcional)
    por_caracteristica = dict(
        requisitos.exclude(subcaracteristica_calidad=None).order_by()
        .values_list('subcaracteristica_calidad__caracteristica_calidad__nombre').annotate(n=Count('pk')))
    caracteristicas = [c for c in CaracteristicaCalidad.objects.values_list('nombre', flat=True)]
    caracteristicas.sort(key=lambda c: -por_caracteristica.get(c, 0))

    # Defectos detectados por tipo (todos, y cuántos siguen abiertos)
    detectados = dict(Defecto.objects.filter(requisito__in=requisitos).order_by()
                      .values_list('tipo_defecto__nombre').annotate(n=Count('pk')))
    sin_resolver = dict(abiertos.order_by().values_list('tipo_defecto__nombre').annotate(n=Count('pk')))
    tipos = list(TipoDefecto.objects.values_list('nombre', flat=True))

    # Human-in-the-loop: qué hizo el analista con las sugerencias EARS
    decisiones = dict(SugerenciaEars.objects.filter(requisito__in=requisitos)
                      .exclude(decision=DecisionSugerencia.PENDIENTE).order_by()
                      .values_list('decision').annotate(n=Count('pk')))
    decididas = sum(decisiones.values())

    return {
        'total_proyectos': proyectos.count(),
        'total_requisitos': total,
        'porcentaje_aprobados': round(aprobados * 100 / total) if total else 0,
        'defectos_abiertos': abiertos.count(),
        'por_estado': {'labels': [e for _, e in EstadoFlujo.choices],
                       'valores': [v for v, _ in EstadoFlujo.choices],  # el gráfico colorea por estado
                       'datos': [por_estado.get(v, 0) for v, _ in EstadoFlujo.choices]},
        'por_categoria': {'labels': caracteristicas,
                          'datos': [por_caracteristica.get(c, 0) for c in caracteristicas]},
        'por_defecto': {'labels': tipos,
                        'detectados': [detectados.get(t, 0) for t in tipos],
                        'abiertos': [sin_resolver.get(t, 0) for t in tipos]},
        'sugerencias': {
            'labels': [e for v, e in DecisionSugerencia.choices if v != DecisionSugerencia.PENDIENTE],
            'valores': [v for v, _ in DecisionSugerencia.choices if v != DecisionSugerencia.PENDIENTE],
            'datos': [decisiones.get(v, 0) for v, _ in DecisionSugerencia.choices if v != DecisionSugerencia.PENDIENTE],
            'decididas': decididas,
            'aceptacion': round(decisiones.get(DecisionSugerencia.ACEPTADA, 0) * 100 / decididas) if decididas else 0,
        },
    }
