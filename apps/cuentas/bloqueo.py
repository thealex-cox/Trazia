"""
Bloqueo temporal del inicio de sesión ante intentos fallidos (fuerza bruta).

- Por cuenta: BLOQUEO_INTENTOS_CUENTA fallos en BLOQUEO_VENTANA_MIN minutos bloquean esa cuenta
  durante el resto de la ventana. Los intentos por usuario y por correo de la misma cuenta suman juntos.
- Por IP: BLOQUEO_INTENTOS_IP fallos (sobre cualquier cuenta) bloquean esa dirección: frena a quien
  prueba muchas cuentas con una misma contraseña.
- Mientras dura el bloqueo no se comprueba la contraseña, ni siquiera la correcta.
- Al bloquearse una cuenta se avisa a su dueño por correo y queda en la auditoría.
- Entrar bien borra los intentos de esa cuenta. El administrador puede desbloquear desde Usuarios y roles.

Los límites se cambian en config/settings.py (o en el .env).
"""

from datetime import timedelta
from math import ceil

from django.conf import settings
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from .models import IntentoIngreso


def _ajuste(nombre, defecto):
    return getattr(settings, nombre, defecto)


def limites():
    return {'cuenta': _ajuste('BLOQUEO_INTENTOS_CUENTA', 5), 'ip': _ajuste('BLOQUEO_INTENTOS_IP', 20),
            'ventana': timedelta(minutes=_ajuste('BLOQUEO_VENTANA_MIN', 15))}


def usuario_de(texto):
    """La cuenta a la que se refiere lo escrito en «Usuario o correo», o None."""
    texto = (texto or '').strip()
    if not texto:
        return None
    campo = 'email__iexact' if '@' in texto else 'username__iexact'
    return get_user_model().objects.filter(**{campo: texto}).first()


def clave_de(texto):
    usuario = usuario_de(texto)
    return f'u:{usuario.pk}' if usuario else (texto or '').strip().lower()[:160]


def _recientes(**filtro):
    return IntentoIngreso.objects.filter(creado_en__gte=timezone.now() - limites()['ventana'], **filtro)


def _minutos_hasta_liberar(intentos, maximo):
    """Si hay `maximo` o más intentos en la ventana, minutos hasta que el más antiguo que cuenta salga de ella."""
    fechas = list(intentos.order_by('-creado_en').values_list('creado_en', flat=True)[:maximo])
    if len(fechas) < maximo:
        return 0
    libera = fechas[-1] + limites()['ventana']
    return max(1, ceil((libera - timezone.now()).total_seconds() / 60))


def minutos_bloqueado(texto, ip):
    """Minutos que faltan para poder volver a intentar (0 si no hay bloqueo)."""
    lim = limites()
    por_cuenta = _minutos_hasta_liberar(_recientes(cuenta=clave_de(texto)), lim['cuenta']) if texto else 0
    por_ip = _minutos_hasta_liberar(_recientes(ip=ip), lim['ip']) if ip else 0
    return max(por_cuenta, por_ip)


def intentos_restantes(texto):
    return max(0, limites()['cuenta'] - _recientes(cuenta=clave_de(texto)).count())


def registrar_fallo(texto, ip):
    """Anota el intento fallido. Si con él se bloquea la cuenta, avisa a su dueño y lo deja en la auditoría."""
    from apps.core import correo
    from apps.core.actividad import registrar

    IntentoIngreso.objects.filter(creado_en__lt=timezone.now() - timedelta(days=1)).delete()  # limpieza
    clave = clave_de(texto)
    IntentoIngreso.objects.create(cuenta=clave, ip=ip)
    lim = limites()
    if _recientes(cuenta=clave).count() != lim['cuenta']:  # solo al llegar al límite, no en cada intento extra
        return False
    usuario = usuario_de(texto)
    minutos = int(lim['ventana'].total_seconds() // 60)
    registrar(None, None, 'bloqueo_ingreso',
              f'Ingreso bloqueado {minutos} min para «{(texto or "")[:60]}» tras {lim["cuenta"]} intentos fallidos')
    if usuario:
        correo.avisar(
            [usuario], 'Bloqueamos el ingreso a tu cuenta por seguridad',
            'Hubo varios intentos fallidos de entrar a tu cuenta',
            f'Alguien escribió mal la contraseña de tu cuenta {lim["cuenta"]} veces seguidas'
            f'{f" desde la dirección {ip}" if ip else ""}. Por seguridad, el ingreso queda bloqueado '
            f'durante {minutos} minutos.\n\nSi fuiste tú, espera y vuelve a intentarlo, o restablece tu contraseña. '
            'Si no fuiste tú, te recomendamos cambiarla.',
            boton=('Restablecer mi contraseña', reverse('cuentas:clave_olvide')), de_cuenta=True)
    return True


def limpiar(usuario):
    """Entró bien (o el administrador lo desbloqueó): se olvidan sus intentos fallidos."""
    IntentoIngreso.objects.filter(cuenta=f'u:{usuario.pk}').delete()


def esta_bloqueado(usuario):
    """Para la lista de usuarios: ¿la cuenta está bloqueada ahora?"""
    return _minutos_hasta_liberar(_recientes(cuenta=f'u:{usuario.pk}'), limites()['cuenta']) > 0
