"""
Cierre de la sesión por inactividad.

- Sin «Mantener sesión iniciada»: se cierra tras SESION_INACTIVIDAD_MIN minutos sin actividad (y al cerrar el navegador).
- Con «Mantener sesión iniciada»: tras SESION_INACTIVIDAD_RECORDAR_HORAS horas sin actividad.

Cuenta como actividad cualquier página o acción. El aviso del navegador (static/js/app.js) consulta
`sesion/estado/` sin renovarla y, si la persona pulsa «Seguir conectado», llama a `sesion/renovar/`.
"""

import time

from django.conf import settings
from django.contrib import auth
from django.http import HttpResponseRedirect, JsonResponse
from django.urls import reverse
from django.utils.http import urlencode

ULTIMA = 'ultima_actividad'
RECORDAR = 'recordar_sesion'
GUARDAR_CADA = 60  # segundos: no se escribe la sesión en cada petición


def limite_segundos(request):
    if request.session.get(RECORDAR):
        return int(getattr(settings, 'SESION_INACTIVIDAD_RECORDAR_HORAS', 8) * 3600)
    return int(getattr(settings, 'SESION_INACTIVIDAD_MIN', 30) * 60)


def restante_segundos(request):
    ultima = request.session.get(ULTIMA)
    if ultima is None:
        return limite_segundos(request)
    return max(0, int(limite_segundos(request) - (time.time() - ultima)))


class MiddlewareInactividad:
    """Va después de AuthenticationMiddleware. Cierra la sesión vencida y anota la última actividad."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            ahora = time.time()
            ultima = request.session.get(ULTIMA)
            if ultima is not None and ahora - ultima > limite_segundos(request):
                return self._cerrar(request)
            consulta = request.path == reverse('cuentas:sesion_estado')  # mirar el reloj no cuenta como actividad
            if not consulta and (ultima is None or ahora - ultima > GUARDAR_CADA):
                request.session[ULTIMA] = ahora
        return self.get_response(request)

    def _cerrar(self, request):
        destino = request.get_full_path()
        request.cierre_por_inactividad = True  # la auditoría lo anota distinto de un «Cerró sesión»
        auth.logout(request)
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest' or request.path.startswith('/cuentas/sesion/'):
            return JsonResponse({'activa': False, 'restante': 0}, status=401)
        login = reverse('cuentas:login')
        parametros = {'inactividad': '1'}
        if request.method == 'GET':
            parametros['next'] = destino
        return HttpResponseRedirect(f'{login}?{urlencode(parametros)}')
