from django.shortcuts import render

from apps.cuentas.roles import ACCESOS, ROLES, acceso, rol_de
from apps.proyectos.permisos import proyectos_visibles
from apps.proyectos.servicios import con_resumen

from .datos_demo import HISTORIAL, METRICAS


@acceso('dashboard')
def dashboard(request):
    return render(request, 'core/dashboard.html', {
        'metricas': METRICAS,
        'proyectos': con_resumen(proyectos_visibles(request.user).order_by('-actualizado_en'), limite=5),
        'historial': HISTORIAL,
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
