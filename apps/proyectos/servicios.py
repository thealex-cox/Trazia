"""Consultas de resumen de proyectos que usan varias pantallas (lista, detalle, panel)."""

from django.db.models import Count, Prefetch, Q

from apps.catalogos.models import FasePipeline
from apps.core.opciones import EstadoEjecucion, EstadoFlujo

from .models import ProyectoMiembro, RolMiembro


def con_resumen(proyectos, limite=None):
    """
    Agrega a cada proyecto: total_requisitos, aprobados, analistas, revisores
    y fase (cuántas fases completó la última ejecución del pipeline).

    Los conteos se calculan en la BD con annotate (una sola consulta) en lugar
    de contar proyecto por proyecto.
    """
    proyectos = proyectos.annotate(
        total_requisitos=Count('requisitos', distinct=True),
        aprobados=Count('requisitos', filter=Q(requisitos__estado=EstadoFlujo.APROBADO), distinct=True),
    ).prefetch_related(
        Prefetch('proyectomiembro_set', queryset=ProyectoMiembro.objects.select_related('usuario'),
                 to_attr='equipo'),
    )
    resultado = list(proyectos[:limite] if limite else proyectos)
    for p in resultado:
        p.analistas = [m.usuario for m in p.equipo if m.rol_en_proyecto == RolMiembro.ANALISTA]
        p.revisores = [m.usuario for m in p.equipo if m.rol_en_proyecto == RolMiembro.REVISOR]
        ultima = p.ejecuciones.first()  # ordering = ['-iniciado_en']
        p.fase = ultima.fases.filter(estado=EstadoEjecucion.COMPLETADA).count() if ultima else 0
    return resultado


def avance_pipeline(proyecto):
    """
    Las 6 fases del catálogo con el estado que tuvieron en la última ejecución.
    Si nunca se ejecutó, todas quedan como 'pendiente'.
    """
    ultima = proyecto.ejecuciones.first()
    estados = {}
    if ultima:
        estados = {f.fase_pipeline_id: f for f in ultima.fases.all()}
    fases = []
    # Si ninguna fase está en curso, la siguiente pendiente es la que espera una acción del analista
    esperando = (ultima is not None and ultima.estado == EstadoEjecucion.EN_CURSO
                 and not ultima.fases.filter(estado=EstadoEjecucion.EN_CURSO).exists())
    for fase in FasePipeline.objects.all():
        ejecutada = estados.get(fase.pk)
        fases.append({
            'n': fase.numero, 'nombre': fase.nombre, 'icono': fase.icono, 'detalle': fase.descripcion,
            'estado': ejecutada.estado if ejecutada else EstadoEjecucion.PENDIENTE,
            'resultado': ejecutada.resumen_resultado if ejecutada else '',
            'duracion': _duracion(ejecutada.duracion_ms) if ejecutada else '',
        })
        # La primera fase pendiente de una ejecución en curso es la que espera al analista
        if esperando and fases[-1]['estado'] == EstadoEjecucion.PENDIENTE:
            fases[-1].update(estado=EstadoEjecucion.EN_CURSO, resultado='Lista para ejecutarse')
            esperando = False
    return fases


def _duracion(ms):
    if ms is None:
        return ''
    return f'{ms} ms' if ms < 1000 else f'{ms / 1000:.1f} s'
