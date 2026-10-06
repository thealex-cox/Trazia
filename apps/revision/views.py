from django.shortcuts import render

from apps.core.datos_demo import OBSERVACIONES, PROYECTOS, REQUISITOS
from apps.cuentas.roles import acceso


@acceso('revision')
def bandeja(request):
    return render(request, 'revision/bandeja.html', {
        'proyectos': [p for p in PROYECTOS if p['estado'] in ('En revisión', 'Observado')],
        'requisitos': [r for r in REQUISITOS if r['estado'] in ('En revisión', 'Observado')],
        'observaciones': OBSERVACIONES,
    })
