from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.core.actividad import registrar
from apps.core.datos_demo import FASES_PIPELINE, REQUISITOS, TEXTO_ORIGEN
from apps.core.opciones import EstadoFlujo
from apps.cuentas.roles import ANALISTA, acceso
from apps.revision.models import EstadoObservacion, Observacion

from .forms import MiembroForm, ProyectoForm, usuarios_con_rol
from .models import ProyectoMiembro, RolMiembro
from .permisos import obtener_proyecto, proyectos_visibles, puede_gestionar
from .servicios import avance_pipeline, con_resumen


@acceso('proyectos')
def lista(request):
    proyectos = proyectos_visibles(request.user)

    # Filtros de la barra superior (llegan por GET: ?q=...&estado=...&analista=...)
    filtros = {k: request.GET.get(k, '').strip() for k in ('q', 'estado', 'analista')}
    if filtros['q']:
        proyectos = proyectos.filter(
            Q(nombre__icontains=filtros['q']) | Q(cliente__nombre__icontains=filtros['q'])
            | Q(codigo__icontains=filtros['q']))
    if filtros['estado']:
        proyectos = proyectos.filter(estado=filtros['estado'])
    if filtros['analista'].isdigit():
        proyectos = proyectos.filter(
            proyectomiembro__usuario_id=filtros['analista'],
            proyectomiembro__rol_en_proyecto=RolMiembro.ANALISTA)

    form = ProyectoForm(initial={'analista': request.user.pk})
    return render(request, 'proyectos/lista.html', {
        'proyectos': con_resumen(proyectos),
        'filtros': filtros,
        'estados': EstadoFlujo.choices,
        'analistas': usuarios_con_rol(ANALISTA),
        'form': form,
    })


@acceso('gestion_proyectos')
@require_POST
def crear(request):
    form = ProyectoForm(request.POST)
    if form.is_valid():
        proyecto = form.save(creado_por=request.user)
        registrar(request.user, proyecto, 'crear_proyecto', f'Creó el proyecto {proyecto.codigo}')
        messages.success(request, f'Proyecto {proyecto.codigo} creado.')
        return redirect('proyectos:detalle', pk=proyecto.pk)
    # Con errores se vuelve a mostrar la lista con el modal abierto
    return render(request, 'proyectos/lista.html', {
        'proyectos': con_resumen(proyectos_visibles(request.user)),
        'filtros': {}, 'estados': EstadoFlujo.choices, 'analistas': usuarios_con_rol(ANALISTA),
        'form': form, 'abrir_modal': True,
    })


@acceso('proyectos')
def detalle(request, pk):
    proyecto = obtener_proyecto(request, pk)
    resumen = con_resumen(proyectos_visibles(request.user).filter(pk=pk))[0]
    gestiona = puede_gestionar(request.user, proyecto)
    return render(request, 'proyectos/detalle.html', {
        'proyecto': proyecto,
        'resumen': resumen,
        'fases': avance_pipeline(proyecto),
        'requisitos': proyecto.requisitos.select_related('modulo').order_by('-actualizado_en')[:5],
        'observaciones_abiertas': Observacion.objects.filter(
            requisito__proyecto=proyecto, estado=EstadoObservacion.ABIERTA).count(),
        'fuentes': proyecto.fuentes.select_related('tipo_fuente'),
        'equipo': proyecto.proyectomiembro_set.select_related('usuario').order_by('rol_en_proyecto'),
        'historial': proyecto.actividades.select_related('usuario')[:8],
        'puede_gestionar': gestiona,
        'form_editar': ProyectoForm(instance=proyecto) if gestiona else None,
        'form_miembro': MiembroForm(proyecto=proyecto) if gestiona else None,
    })


def _proyecto_gestionable(request, pk):
    proyecto = obtener_proyecto(request, pk)
    if not puede_gestionar(request.user, proyecto):
        raise PermissionDenied('Gestión del proyecto')
    return proyecto


@require_POST
def editar(request, pk):
    proyecto = _proyecto_gestionable(request, pk)
    form = ProyectoForm(request.POST, instance=proyecto)
    if form.is_valid():
        form.save()
        registrar(request.user, proyecto, 'editar_proyecto', 'Editó los datos del proyecto')
        messages.success(request, 'Datos del proyecto actualizados.')
    else:
        errores = '; '.join(e for lista in form.errors.values() for e in lista)
        messages.error(request, f'No se guardaron los cambios: {errores}')
    return redirect('proyectos:detalle', pk=pk)


@require_POST
def agregar_miembro(request, pk):
    proyecto = _proyecto_gestionable(request, pk)
    form = MiembroForm(request.POST, proyecto=proyecto)
    if form.is_valid():
        miembro = form.save()
        nombre = miembro.usuario.get_full_name() or miembro.usuario.username
        registrar(request.user, proyecto, 'asignar_miembro',
                  f'Agregó a {nombre} como {miembro.get_rol_en_proyecto_display()}')
        messages.success(request, f'{nombre} se agregó al equipo.')
    else:
        messages.error(request, 'Selecciona un usuario válido.')
    return redirect('proyectos:detalle', pk=pk)


@require_POST
def quitar_miembro(request, pk, miembro_pk):
    proyecto = _proyecto_gestionable(request, pk)
    miembro = get_object_or_404(ProyectoMiembro, pk=miembro_pk, proyecto=proyecto)
    analistas = proyecto.proyectomiembro_set.filter(rol_en_proyecto=RolMiembro.ANALISTA)
    if miembro.rol_en_proyecto == RolMiembro.ANALISTA and analistas.count() == 1:
        messages.error(request, 'El proyecto debe tener al menos un analista.')
        return redirect('proyectos:detalle', pk=pk)
    nombre = miembro.usuario.get_full_name() or miembro.usuario.username
    miembro.delete()
    registrar(request.user, proyecto, 'quitar_miembro', f'Quitó a {nombre} del equipo')
    messages.success(request, f'{nombre} ya no forma parte del equipo.')
    return redirect('proyectos:detalle', pk=pk)


# --- Pantallas que se completan en las partes 3 y 4 (aún con datos de demostración) ---

@acceso('ingesta')
def ingesta(request, pk):
    proyecto = obtener_proyecto(request, pk)
    return render(request, 'proyectos/ingesta.html', {'proyecto': proyecto, 'texto': TEXTO_ORIGEN})


@acceso('pipeline')
def pipeline(request, pk):
    proyecto = obtener_proyecto(request, pk)
    return render(request, 'proyectos/pipeline.html', {
        'proyecto': proyecto,
        'fases': FASES_PIPELINE,
        'texto': TEXTO_ORIGEN,
        'requisitos': REQUISITOS,
    })
