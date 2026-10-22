from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.cuentas.roles import acceso

from .models import (
    CaracteristicaCalidad, FasePipeline, ModeloLenguaje, PatronEars, ReglaLexica, TipoFuente,
)


@acceso('catalogos')
def index(request):
    return render(request, 'catalogos/index.html', {
        'plantillas': PatronEars.objects.all(),
        # prefetch_related trae todas las subcaracterísticas en una sola consulta extra
        'taxonomia': CaracteristicaCalidad.objects.prefetch_related('subcaracteristicas'),
        'reglas': ReglaLexica.objects.select_related('tipo_defecto'),
        'fases': FasePipeline.objects.all(),
        'modelos': ModeloLenguaje.objects.all(),
        'tipos_fuente': TipoFuente.objects.all(),
    })


@acceso('catalogos')
@require_POST
def alternar_regla(request, pk):
    """Activa o desactiva una regla léxica (interruptor de la tabla)."""
    regla = get_object_or_404(ReglaLexica, pk=pk)
    regla.activa = not regla.activa
    regla.save(update_fields=['activa'])
    estado = 'activada' if regla.activa else 'desactivada'
    messages.success(request, f'Regla {regla.codigo} {estado}.')
    return redirect('/catalogos/#reglas')
