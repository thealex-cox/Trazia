from django.shortcuts import render

from apps.core.datos_demo import PLANTILLAS_EARS, REGLAS_LEXICAS, TAXONOMIA_ISO25010
from apps.cuentas.roles import acceso


@acceso('catalogos')
def index(request):
    return render(request, 'catalogos/index.html', {
        'plantillas': PLANTILLAS_EARS,
        'taxonomia': TAXONOMIA_ISO25010,
        'reglas': REGLAS_LEXICAS,
    })
