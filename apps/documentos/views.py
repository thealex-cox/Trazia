from django.shortcuts import render

from apps.core.datos_demo import GLOSARIO, PROYECTOS, REQUISITOS
from apps.cuentas.roles import acceso


@acceso('srs')
def srs(request, pk):
    requisitos = REQUISITOS
    return render(request, 'documentos/srs.html', {
        'proyecto': PROYECTOS[0],
        'funcionales': [r for r in requisitos if r['tipo'] == 'Funcional'],
        'no_funcionales': [r for r in requisitos if r['tipo'] == 'No funcional'],
        'requisitos': requisitos,
        'total': len(requisitos),
        'aprobados': sum(1 for r in requisitos if r['estado'] == 'Aprobado'),
        'glosario': GLOSARIO,
    })
