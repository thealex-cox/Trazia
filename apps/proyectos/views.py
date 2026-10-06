from django.shortcuts import render

from apps.core.datos_demo import FASES_PIPELINE, HISTORIAL, PROYECTOS, REQUISITOS, TEXTO_ORIGEN, USUARIOS
from apps.cuentas.roles import acceso


@acceso('proyectos')
def lista(request):
    return render(request, 'proyectos/lista.html', {'proyectos': PROYECTOS, 'usuarios': USUARIOS})


@acceso('proyectos')
def detalle(request, pk):
    return render(request, 'proyectos/detalle.html', {
        'proyecto': PROYECTOS[0],
        'fases': FASES_PIPELINE,
        'requisitos': REQUISITOS[:5],
        'historial': HISTORIAL,
    })


@acceso('ingesta')
def ingesta(request, pk):
    return render(request, 'proyectos/ingesta.html', {'proyecto': PROYECTOS[0], 'texto': TEXTO_ORIGEN})


@acceso('pipeline')
def pipeline(request, pk):
    return render(request, 'proyectos/pipeline.html', {
        'proyecto': PROYECTOS[0],
        'fases': FASES_PIPELINE,
        'texto': TEXTO_ORIGEN,
        'requisitos': REQUISITOS,
    })
