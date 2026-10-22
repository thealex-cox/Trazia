from django.db.models import Count, Q
from django.shortcuts import render

from apps.core.datos_demo import ESTADOS, HISTORIAL, OBSERVACIONES, PLANTILLAS_EARS, PROYECTOS, REQUISITOS
from apps.core.opciones import EstadoFlujo
from apps.cuentas.roles import acceso
from apps.proyectos.permisos import obtener_proyecto

from .models import Prioridad, TipoRequisito


@acceso('requisitos')
def lista(request, pk):
    proyecto = obtener_proyecto(request, pk)
    requisitos = proyecto.requisitos.select_related(
        'modulo', 'patron_ears', 'subcaracteristica_calidad__caracteristica_calidad'
    ).prefetch_related('defectos__tipo_defecto')

    filtros = {k: request.GET.get(k, '').strip() for k in ('q', 'tipo', 'modulo', 'prioridad', 'estado')}
    if filtros['q']:
        requisitos = requisitos.filter(
            Q(codigo__icontains=filtros['q']) | Q(enunciado_final__icontains=filtros['q'])
            | Q(fragmentos__texto__icontains=filtros['q'])).distinct()
    for campo in ('tipo', 'prioridad', 'estado'):
        if filtros[campo]:
            requisitos = requisitos.filter(**{campo: filtros[campo]})
    if filtros['modulo'].isdigit():
        requisitos = requisitos.filter(modulo_id=filtros['modulo'])

    conteo = dict(proyecto.requisitos.order_by().values_list('estado').annotate(n=Count('pk')))
    return render(request, 'requisitos/lista.html', {
        'proyecto': proyecto,
        'requisitos': requisitos.prefetch_related('fragmentos'),
        'filtros': filtros,
        'estados': [(valor, etiqueta, conteo.get(valor, 0)) for valor, etiqueta in EstadoFlujo.choices],
        'tipos': TipoRequisito.choices,
        'prioridades': Prioridad.choices,
        'modulos': proyecto.modulos.all(),
    })


@acceso('requisitos')
def detalle(request, pk, codigo):
    requisito = next((r for r in REQUISITOS if r['id'] == codigo), REQUISITOS[1])
    return render(request, 'requisitos/detalle.html', {
        'proyecto': PROYECTOS[0],
        'requisito': requisito,
        'plantillas': PLANTILLAS_EARS,
        'observaciones': [o for o in OBSERVACIONES if o['requisito'] == requisito['id']],
        'historial': HISTORIAL[:3],
    })


@acceso('trazabilidad')
def trazabilidad(request, pk):
    modulos = list(dict.fromkeys(r['modulo'] for r in REQUISITOS))
    matriz = [{'modulo': m, 'celdas': [r['modulo'] == m for r in REQUISITOS]} for m in modulos]
    return render(request, 'requisitos/trazabilidad.html', {
        'proyecto': PROYECTOS[0],
        'requisitos': REQUISITOS,
        'matriz': matriz,
    })
