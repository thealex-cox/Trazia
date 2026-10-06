from django.shortcuts import render

from apps.cuentas.roles import ACCESOS, ROLES, acceso, rol_de

from .datos_demo import HISTORIAL, METRICAS, PROYECTOS


@acceso('dashboard')
def dashboard(request):
    return render(request, 'core/dashboard.html', {
        'metricas': METRICAS,
        'proyectos': PROYECTOS,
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
