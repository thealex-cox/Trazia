from django.contrib.auth.decorators import login_not_required
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, render

from .models import Diapositiva, PreguntaFrecuente


def pagina_inicio(request):
    """Página pública. La llama core.views.inicio cuando no hay sesión."""
    from apps.catalogos.models import FasePipeline
    from apps.documentos.models import VersionSrs
    from apps.proyectos.models import Proyecto
    from apps.requisitos.models import Defecto, Requisito
    cifras = [
        (Proyecto.objects.count(), 'proyectos'),
        (Requisito.objects.count(), 'requisitos especificados'),
        (Defecto.objects.count(), 'defectos detectados'),
        (VersionSrs.objects.count(), 'versiones de SRS generadas'),
    ]
    return render(request, 'portada/inicio.html', {
        'diapositivas': Diapositiva.visibles(),
        'preguntas': PreguntaFrecuente.objects.filter(activa=True),
        'fases': FasePipeline.objects.all(),
        'cifras': cifras if cifras[1][0] else [],  # sin datos no se muestran contadores en cero
    })


@login_not_required
def imagen(request, pk):
    """Imagen de una diapositiva. Solo se entregan estas imágenes: el resto de media/ no es público."""
    diapositiva = get_object_or_404(Diapositiva, pk=pk)
    if not diapositiva.imagen or not (diapositiva.vigente or request.user.is_staff):
        raise Http404
    try:
        return FileResponse(diapositiva.imagen.open('rb'))
    except FileNotFoundError:
        raise Http404
