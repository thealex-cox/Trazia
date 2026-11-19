import csv

from django.contrib.auth.decorators import login_not_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.cuentas.roles import ACCESOS, ROLES, acceso, rol_de
from apps.proyectos.permisos import proyectos_visibles
from apps.proyectos.servicios import con_resumen
from apps.requisitos.models import Requisito

from . import auditoria as bitacora
from . import avisos, indicadores, metricas, mi_trabajo
from .busqueda import buscar_en, patron
from .models import RegistroActividad


@login_not_required
def inicio(request):
    """La raíz del sitio: el panel para quien inició sesión y la página de inicio pública para el resto."""
    if not request.user.is_authenticated:
        from apps.portada.views import pagina_inicio
        return pagina_inicio(request)
    return dashboard(request)


@acceso('dashboard')
def dashboard(request):
    visibles = proyectos_visibles(request.user)
    return render(request, 'core/dashboard.html', {
        'mi_trabajo': mi_trabajo.para(request.user),
        'metricas': metricas.calcular(visibles),
        'proyectos': con_resumen(visibles.order_by('-actualizado_en'), limite=5),
        'historial': RegistroActividad.objects.filter(proyecto__in=visibles)
                                              .select_related('usuario', 'proyecto')[:8],
    })


def _proyectos_indicadores(request):
    """Proyectos visibles, o solo el elegido en ?proyecto= (si es visible)."""
    visibles = proyectos_visibles(request.user)
    elegido = request.GET.get('proyecto', '')
    if elegido.isdigit():
        return visibles, visibles.filter(pk=elegido), elegido
    return visibles, visibles, ''


@acceso('dashboard')
def indicadores_proceso(request):
    """Indicadores de eficiencia del proceso (tiempos, rondas, defectos, IA) para evaluar el sistema."""
    visibles, proyectos, elegido = _proyectos_indicadores(request)
    datos = indicadores.calcular(proyectos)
    return render(request, 'core/indicadores.html', {
        'datos': datos,
        'graficos': {'rondas': datos['rondas']['reparto'], 'categorias': datos['observaciones']['categorias'],
                     'defectos': {'labels': [t['nombre'] for t in datos['defectos']['tipos']],
                                  'detectados': [t['detectados'] for t in datos['defectos']['tipos']],
                                  'resueltos': [t['resueltos'] for t in datos['defectos']['tipos']]}},
        'proyectos': visibles.order_by('codigo'),
        'elegido': elegido,
    })


@acceso('dashboard')
def indicadores_csv(request):
    """Datos de proceso por requisito en CSV (separador ';', abre directo en Excel en español)."""
    _, proyectos, elegido = _proyectos_indicadores(request)
    nombre = f'indicadores_{proyectos.first().codigo if elegido and proyectos.exists() else "proyectos"}'
    respuesta = HttpResponse(content_type='text/csv; charset=utf-8')
    respuesta['Content-Disposition'] = f'attachment; filename="{nombre}_{timezone.localdate():%Y%m%d}.csv"'
    respuesta.write('﻿')  # BOM: Excel reconoce las tildes
    escritor = csv.writer(respuesta, delimiter=';')
    escritor.writerow(indicadores.COLUMNAS_CSV)
    escritor.writerows(indicadores.filas_por_requisito(proyectos))
    return respuesta


@login_not_required
def salud(request):
    """
    Chequeo de salud para Docker o el proveedor de hosting: 200 si la aplicación y la base de datos
    responden, 503 si no. No muestra datos ni detalles del error.
    """
    from django.db import connection
    from django.http import JsonResponse
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
    except Exception:
        return JsonResponse({'estado': 'sin base de datos'}, status=503)
    return JsonResponse({'estado': 'ok'})


@acceso('ayuda')
def ayuda(request):
    matriz = [
        {'modulo': nombre, 'accesos': [rol in roles for rol in ROLES]}
        for nombre, roles in ACCESOS.values()
    ]
    return render(request, 'core/ayuda.html', {
        'roles': ROLES,
        'matriz': matriz,
        'mi_rol': rol_de(request.user),
    })


@require_POST
def avisos_vistos(request):
    """La campanita se abrió: lo que había hasta ahora deja de contar como nuevo."""
    avisos.marcar_vistos(request.user)
    return HttpResponse(status=204)


LIMITE_BUSQUEDA = 30


@acceso('dashboard')
def buscar(request):
    """Buscador de la barra superior: proyectos y requisitos de los proyectos que el usuario puede ver."""
    q = ' '.join(request.GET.get('q', '').split())[:100]
    proyectos = requisitos = []
    total_requisitos = 0
    if len(q) >= 2:
        visibles = proyectos_visibles(request.user)
        regex = patron(q)  # sin distinguir tildes
        proyectos = list(visibles.filter(
            Q(nombre__iregex=regex) | Q(codigo__iregex=regex) | Q(cliente__nombre__iregex=regex)
            | Q(descripcion__iregex=regex)).order_by('-actualizado_en')[:LIMITE_BUSQUEDA])
        encontrados = (Requisito.objects
                       .filter(proyecto__in=visibles)
                       .filter(Q(codigo__iregex=regex) | Q(enunciado_final__iregex=regex)
                               | Q(modulo__nombre__iregex=regex) | Q(fragmentos__texto__iregex=regex))
                       .distinct())
        total_requisitos = encontrados.count()
        requisitos = list(encontrados.select_related('proyecto', 'modulo').prefetch_related('fragmentos')
                          .order_by('proyecto__nombre', 'codigo')[:LIMITE_BUSQUEDA])
        for r in requisitos:
            # Se muestra el enunciado validado o, si aún no hay, el texto de origen donde aparece
            origen = next((f.texto for f in r.fragmentos.all() if buscar_en(f.texto, q)), '')
            r.texto_resultado = r.enunciado_final if buscar_en(r.enunciado_final, q) or not origen else origen
            r.desde_origen = r.texto_resultado != r.enunciado_final
    return render(request, 'core/buscar.html', {
        'q': q, 'busqueda': q, 'proyectos': proyectos, 'requisitos': requisitos,
        'total_requisitos': total_requisitos, 'limite': LIMITE_BUSQUEDA,
    })


@acceso('auditoria')
def auditoria(request):
    """Bitácora completa de la plataforma, con filtros. Solo lectura."""
    registros, filtros = bitacora.filtrar(request.GET)
    pagina = Paginator(registros, bitacora.POR_PAGINA).get_page(request.GET.get('pagina'))
    for r in pagina:
        r.cat_clave, r.cat_nombre, r.cat_color = bitacora.categoria(r.accion)
    consulta = request.GET.copy()
    consulta.pop('pagina', None)
    return render(request, 'core/auditoria.html', {
        'pagina': pagina, 'filtros': filtros, 'consulta': consulta.urlencode(),
        'hay_filtros': any(filtros.values()), **bitacora.opciones_de_filtro(),
    })


@acceso('auditoria')
def auditoria_csv(request):
    """Los mismos registros filtrados, para abrir en Excel o adjuntar a un informe."""
    registros, _ = bitacora.filtrar(request.GET)
    respuesta = HttpResponse(content_type='text/csv; charset=utf-8')
    respuesta['Content-Disposition'] = 'attachment; filename="auditoria_trazia.csv"'
    respuesta.write('﻿')  # BOM: Excel reconoce las tildes
    escritor = csv.writer(respuesta)
    escritor.writerow(['Fecha', 'Usuario', 'Nombre', 'Categoría', 'Acción', 'Proyecto', 'Requisito',
                       'Descripción', 'IP'])
    for r in registros.iterator():
        u = r.usuario
        escritor.writerow([
            timezone.localtime(r.creado_en).strftime('%d/%m/%Y %H:%M:%S'),
            u.username if u else '', (u.get_full_name() if u else '') or '',
            bitacora.categoria(r.accion)[1], r.accion, r.proyecto_codigo,
            r.requisito.codigo if r.requisito else '', r.descripcion, r.ip or '',
        ])
    return respuesta
