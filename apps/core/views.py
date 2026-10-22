from django.shortcuts import render

from apps.cuentas.roles import ACCESOS, ROLES, acceso, rol_de
from apps.proyectos.permisos import proyectos_visibles
from apps.proyectos.servicios import con_resumen

from . import metricas
from .models import RegistroActividad


@acceso('dashboard')
def dashboard(request):
    visibles = proyectos_visibles(request.user)
    return render(request, 'core/dashboard.html', {
        'metricas': metricas.calcular(visibles),
        'proyectos': con_resumen(visibles.order_by('-actualizado_en'), limite=5),
        'historial': RegistroActividad.objects.filter(proyecto__in=visibles)
                                              .select_related('usuario', 'proyecto')[:8],
    })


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
