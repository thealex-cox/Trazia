from django.shortcuts import render

from apps.core.datos_demo import ESTADOS, HISTORIAL, OBSERVACIONES, PLANTILLAS_EARS, PROYECTOS, REQUISITOS
from apps.cuentas.roles import acceso


@acceso('requisitos')
def lista(request, pk):
    return render(request, 'requisitos/lista.html', {
        'proyecto': PROYECTOS[0],
        'requisitos': REQUISITOS,
        'estados': ESTADOS,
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
