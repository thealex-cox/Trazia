from pathlib import Path

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.catalogos.models import ModeloLenguaje
from apps.core.actividad import registrar
from apps.core.busqueda import patron
from apps.core.opciones import EstadoEjecucion, EstadoFlujo
from apps.cuentas.roles import ANALISTA, acceso, tiene_acceso
from apps.nlp import proveedores
from apps.nlp.claude import ErrorClaude
from apps.nlp.proveedores import ProveedorNoSoportado
from apps.requisitos import organizacion
from apps.requisitos.models import Requisito
from apps.revision import flujo
from apps.revision.models import EstadoObservacion, Observacion

from . import pasos
from . import pipeline as motor
from .forms import EjecucionForm, IngestaForm, MiembroForm, ModulosAnalistaForm, ProyectoForm, usuarios_con_rol
from .models import ProyectoMiembro, RolMiembro, SituacionProyecto, filtro_situacion
from .permisos import es_lider, obtener_proyecto, proyectos_visibles, puede_gestionar
from .servicios import avance_pipeline, con_resumen, eliminar_proyecto
from .texto import estadisticas


@acceso('proyectos')
def lista(request):
    proyectos = proyectos_visibles(request.user)

    # Filtros de la barra superior (llegan por GET: ?q=...&estado=...&analista=...)
    filtros = {k: request.GET.get(k, '').strip() for k in ('q', 'estado', 'analista', 'situacion')}
    if filtros['q']:
        proyectos = proyectos.filter(
            Q(nombre__iregex=patron(filtros['q'])) | Q(cliente__nombre__iregex=patron(filtros['q']))
            | Q(codigo__iregex=patron(filtros['q'])))
    if filtros['estado']:
        proyectos = proyectos.filter(estado=filtros['estado'])
    if filtros['analista'].isdigit():
        proyectos = proyectos.filter(
            proyectomiembro__usuario_id=filtros['analista'],
            proyectomiembro__rol_en_proyecto=RolMiembro.ANALISTA)
    if filtros['situacion'] in SituacionProyecto.values:
        proyectos = proyectos.filter(filtro_situacion(filtros['situacion']))

    form = ProyectoForm(initial={'analista': request.user.pk})
    return render(request, 'proyectos/lista.html', {
        'proyectos': con_resumen(proyectos),
        'filtros': filtros,
        'estados': EstadoFlujo.choices,
        'situaciones': SituacionProyecto.choices,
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
        'filtros': {}, 'estados': EstadoFlujo.choices, 'situaciones': SituacionProyecto.choices,
        'analistas': usuarios_con_rol(ANALISTA),
        'form': form, 'abrir_modal': True,
    })


@acceso('proyectos')
def detalle(request, pk):
    proyecto = obtener_proyecto(request, pk)
    resumen = con_resumen(proyectos_visibles(request.user).filter(pk=pk))[0]
    gestiona = puede_gestionar(request.user, proyecto)
    guia = pasos.guia(proyecto) if tiene_acceso(request.user, 'ingesta') else None
    if guia and guia['actual'] and not tiene_acceso(request.user, guia['actual']['paso']):
        guia['actual']['url'] = None  # el rol no entra a esa pantalla: solo se muestra el texto
    return render(request, 'proyectos/detalle.html', {
        'guia': guia,
        'proyecto': proyecto,
        'resumen': resumen,
        'fases': avance_pipeline(proyecto),
        'requisitos': proyecto.requisitos.select_related('modulo').order_by('-actualizado_en')[:5],
        'observaciones_abiertas': Observacion.objects.filter(
            requisito__proyecto=proyecto, estado=EstadoObservacion.ABIERTA).count(),
        'fuentes': proyecto.fuentes.select_related('tipo_fuente'),
        'equipo': proyecto.proyectomiembro_set.select_related('usuario', 'funcion_revision')
                  .prefetch_related('modulos')
                  .order_by('rol_en_proyecto', '-es_lider', 'funcion_revision__orden', 'pk'),
        'modulos_proyecto': proyecto.modulos.all(),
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


@acceso('usuarios')  # solo el Administrador
@require_POST
def eliminar(request, pk):
    proyecto = obtener_proyecto(request, pk)
    if request.POST.get('confirmacion', '').strip().upper() != proyecto.codigo:
        messages.error(request, f'Para eliminar escribe exactamente el código {proyecto.codigo}.')
        return redirect('proyectos:detalle', pk=pk)
    codigo, nombre = proyecto.codigo, proyecto.nombre
    eliminar_proyecto(proyecto)
    registrar(request.user, None, 'eliminar_proyecto', f'Eliminó el proyecto {codigo} · {nombre}')
    request.session.pop('proyecto_actual', None)
    messages.success(request, f'Se eliminó el proyecto {codigo} · {nombre} con todos sus datos.')
    return redirect('proyectos:lista')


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
        rol = miembro.get_rol_en_proyecto_display()
        if miembro.rol_en_proyecto == RolMiembro.REVISOR:
            rol += f' ({miembro.nombre_funcion})'
        registrar(request.user, proyecto, 'asignar_miembro', f'Agregó a {nombre} como {rol}')
        messages.success(request, f'{nombre} se agregó al equipo.')
    else:
        messages.error(request, ' '.join(e for lista in form.errors.values() for e in lista)
                       or 'Selecciona un usuario válido.')
    return redirect('proyectos:detalle', pk=pk)


@require_POST
def quitar_miembro(request, pk, miembro_pk):
    proyecto = _proyecto_gestionable(request, pk)
    miembro = get_object_or_404(ProyectoMiembro, pk=miembro_pk, proyecto=proyecto)
    analistas = proyecto.proyectomiembro_set.filter(rol_en_proyecto=RolMiembro.ANALISTA)
    if miembro.rol_en_proyecto == RolMiembro.ANALISTA and analistas.count() == 1:
        messages.error(request, 'El proyecto debe tener al menos un analista.')
        return redirect('proyectos:detalle', pk=pk)
    if miembro.es_lider:
        messages.error(request, 'Es el analista líder: primero pasa el liderazgo a otro analista.')
        return redirect('proyectos:detalle', pk=pk)
    nombre = miembro.usuario.get_full_name() or miembro.usuario.username
    era_revisor = miembro.rol_en_proyecto == RolMiembro.REVISOR
    with transaction.atomic():
        miembro.delete()
        registrar(request.user, proyecto, 'quitar_miembro', f'Quitó a {nombre} del equipo')
        # Sin ese revisor puede que a algunos requisitos ya no les falte ninguna función
        aprobados = flujo.reevaluar_proyecto(proyecto, request.user) if era_revisor else 0
    messages.success(request, f'{nombre} ya no forma parte del equipo.'
                     + (f' {aprobados} requisito(s) quedaron aprobados: ya tenían el visto bueno de las '
                        f'demás funciones.' if aprobados else ''))
    return redirect('proyectos:detalle', pk=pk)


def _analista_del_equipo(request, pk, miembro_pk):
    proyecto = _proyecto_gestionable(request, pk)
    miembro = get_object_or_404(ProyectoMiembro.objects.select_related('usuario'), pk=miembro_pk,
                                proyecto=proyecto, rol_en_proyecto=RolMiembro.ANALISTA)
    return proyecto, miembro


@require_POST
def hacer_lider(request, pk, miembro_pk):
    """Pasa el liderazgo del proyecto a otro analista del equipo (solo hay un líder)."""
    proyecto, miembro = _analista_del_equipo(request, pk, miembro_pk)
    with transaction.atomic():
        proyecto.proyectomiembro_set.filter(es_lider=True).update(es_lider=False)
        miembro.es_lider = True
        miembro.save(update_fields=['es_lider'])
        miembro.modulos.clear()  # el líder responde por todo el proyecto
        nombre = miembro.usuario.get_full_name() or miembro.usuario.username
        registrar(request.user, proyecto, 'asignar_miembro', f'Nombró a {nombre} analista líder')
    messages.success(request, f'{nombre} es ahora el analista líder del proyecto.')
    return redirect('proyectos:detalle', pk=pk)


@require_POST
def modulos_miembro(request, pk, miembro_pk):
    """Cambia los módulos a cargo de un analista."""
    proyecto, miembro = _analista_del_equipo(request, pk, miembro_pk)
    form = ModulosAnalistaForm(request.POST, miembro=miembro)
    if form.is_valid():
        form.save()
        nombre = miembro.usuario.get_full_name() or miembro.usuario.username
        registrar(request.user, proyecto, 'asignar_miembro',
                  f'Asignó a {nombre}: {miembro.descripcion_alcance()}')
        messages.success(request, f'Módulos de {nombre}: {miembro.descripcion_alcance()}.')
    else:
        messages.error(request, 'Elige módulos válidos del proyecto.')
    return redirect('proyectos:detalle', pk=pk)


# --- Ingesta de texto (Parte 3) ---

@acceso('ingesta')
def ingesta(request, pk):
    proyecto = obtener_proyecto(request, pk)
    if request.method == 'POST':
        form = IngestaForm(request.POST, request.FILES)
        if form.is_valid():
            fuentes = form.save(proyecto, request.user)
            for fuente in fuentes:
                registrar(request.user, proyecto, 'cargar_fuente', f'Cargó {fuente}')
            if len(fuentes) == 1:
                messages.success(request, f'Se guardó «{fuentes[0]}».')
            else:
                messages.success(request, f'Se guardaron {len(fuentes)} archivos.')
            return redirect('proyectos:ingesta', pk=pk)
    else:
        form = IngestaForm()
    return render(request, 'proyectos/ingesta.html', {
        'proyecto': proyecto,
        'form': form,
        'fuentes': proyecto.fuentes.select_related('tipo_fuente', 'cargado_por').annotate(
            usos=Count('ejecuciones')),
        'modelos': ModeloLenguaje.objects.filter(activo=True),
    })


@acceso('proyectos')
def ver_fuente(request, pk, fuente_pk):
    proyecto = obtener_proyecto(request, pk)
    fuente = get_object_or_404(proyecto.fuentes.select_related('tipo_fuente', 'cargado_por'), pk=fuente_pk)
    return render(request, 'proyectos/fuente.html', {
        'proyecto': proyecto, 'fuente': fuente, 'stats': estadisticas(fuente.contenido)})


@acceso('proyectos')
def descargar_fuente(request, pk, fuente_pk):
    """Entrega el archivo original solo a quien puede ver el proyecto (no se expone /media/)."""
    proyecto = obtener_proyecto(request, pk)
    fuente = get_object_or_404(proyecto.fuentes, pk=fuente_pk)
    if not fuente.archivo:
        raise Http404('La fuente no tiene archivo original.')
    return FileResponse(fuente.archivo.open('rb'), as_attachment=True,
                        filename=fuente.nombre_archivo or Path(fuente.archivo.name).name)


@acceso('ingesta')
@require_POST
def eliminar_fuente(request, pk, fuente_pk):
    proyecto = obtener_proyecto(request, pk)
    fuente = get_object_or_404(proyecto.fuentes, pk=fuente_pk)
    if fuente.ejecuciones.exists():
        # Borrarla eliminaría en cascada los fragmentos y rompería la trazabilidad
        messages.error(request, f'«{fuente}» ya fue procesada por el pipeline y no se puede eliminar.')
        return redirect('proyectos:ingesta', pk=pk)
    nombre = str(fuente)
    if fuente.archivo:
        fuente.archivo.delete(save=False)
    fuente.delete()
    registrar(request.user, proyecto, 'eliminar_fuente', f'Eliminó {nombre}')
    messages.success(request, f'Se eliminó «{nombre}».')
    return redirect('proyectos:ingesta', pk=pk)


# --- Pipeline (Parte 4) ---

@acceso('pipeline')
def pipeline(request, pk):
    proyecto = obtener_proyecto(request, pk)
    form = EjecucionForm(request.POST or None, proyecto=proyecto)
    if request.method == 'POST' and form.is_valid():
        datos = form.cleaned_data
        try:
            ejecucion = motor.ejecutar(
                proyecto, request.user, list(datos['fuentes']), datos['modelo_lenguaje'],
                filtrar_ruido=datos['filtrar_ruido'], segmentar_oraciones=datos['segmentar_oraciones'],
                detectar_actores=datos['detectar_actores'])
        except (motor.ErrorPipeline, ErrorClaude, ProveedorNoSoportado) as error:
            messages.error(request, str(error))
            return redirect('proyectos:pipeline', pk=pk)
        if ejecucion.estado == EstadoEjecucion.FALLIDA:
            messages.error(request, 'El pipeline falló: ' + ejecucion.fases.first().resumen_resultado)
        else:
            nuevos = Requisito.objects.filter(fragmentos__ejecucion_pipeline=ejecucion).distinct().count()
            registrar(request.user, proyecto, 'ejecutar_pipeline',
                      f'Ejecutó el pipeline sobre {len(datos["fuentes"])} texto(s)')
            messages.success(request, f'Pipeline ejecutado: {nuevos} requisitos candidatos generados.')
        return redirect('proyectos:pipeline', pk=pk)

    ultima = proyecto.ejecuciones.select_related('modelo_lenguaje', 'ejecutado_por').first()
    fragmentos_por_fuente = {}
    if ultima:
        for f in ultima.fragmentos.select_related('fuente_texto').prefetch_related('requisitos'):
            fragmentos_por_fuente.setdefault(f.fuente_texto, []).append(f)
    return render(request, 'proyectos/pipeline.html', {
        'proyecto': proyecto,
        'form': form,
        'fases': avance_pipeline(proyecto),
        'ultima': ultima,
        'fragmentos_por_fuente': fragmentos_por_fuente,
        'requisitos': proyecto.requisitos.select_related(
            'actor', 'subcaracteristica_calidad__caracteristica_calidad', 'patron_ears', 'modulo'
        ).prefetch_related('defectos__tipo_defecto'),
        'puede_reprocesar': ultima is not None and motor.puede_reprocesar(proyecto),
        'puede_organizar': organizacion.puede_organizar(proyecto) and es_lider(request.user, proyecto),
        'primer_pendiente': proyecto.requisitos.filter(enunciado_final='')
                                     .values_list('codigo', flat=True).first(),
    })


@acceso('pipeline')
@require_POST
def reprocesar(request, pk):
    """Borra los resultados y vuelve a procesar todos los textos con las opciones por defecto."""
    proyecto = obtener_proyecto(request, pk)
    if not motor.puede_reprocesar(proyecto):
        messages.error(request, 'No se puede reprocesar: hay requisitos que ya pasaron a revisión o fueron aprobados.')
        return redirect('proyectos:pipeline', pk=pk)
    anterior = proyecto.ejecuciones.first()
    modelo = anterior.modelo_lenguaje if anterior else ModeloLenguaje.objects.filter(activo=True).first()
    if modelo is None:
        messages.error(request, 'No hay modelos de lenguaje activos. Activa uno en Catálogos.')
        return redirect('proyectos:pipeline', pk=pk)
    try:
        proveedores.validar(modelo)
    except (ErrorClaude, ProveedorNoSoportado) as error:
        messages.error(request, str(error))
        return redirect('proyectos:pipeline', pk=pk)
    motor.limpiar_resultados(proyecto)
    ejecucion = motor.ejecutar(proyecto, request.user, list(proyecto.fuentes.all()), modelo)
    registrar(request.user, proyecto, 'reprocesar_pipeline', 'Reprocesó todos los textos del proyecto')
    if ejecucion.estado == EstadoEjecucion.FALLIDA:
        messages.error(request, 'El pipeline falló: ' + ejecucion.fases.first().resumen_resultado)
    else:
        messages.success(request, 'Se reprocesaron todos los textos del proyecto.')
    return redirect('proyectos:pipeline', pk=pk)


@acceso('pipeline')
@require_POST
def organizar(request, pk):
    """Fase 5: módulos, MoSCoW y criterios Given-When-Then (solo completa lo vacío)."""
    proyecto = obtener_proyecto(request, pk)
    if not es_lider(request.user, proyecto):
        messages.error(request, 'La organización modular la hace el analista líder del proyecto.')
        return redirect('proyectos:pipeline', pk=pk)
    if not organizacion.puede_organizar(proyecto):
        faltan = organizacion.pendientes_de_validar(proyecto)
        messages.error(request, f'Primero valida los enunciados EARS: faltan {faltan}.')
        return redirect('proyectos:pipeline', pk=pk)
    resultado = organizacion.ejecutar_fase5(proyecto, request.user)
    messages.success(request, f'Organización modular completada: {resultado["resumen"]}.')
    return redirect('proyectos:pipeline', pk=pk)
