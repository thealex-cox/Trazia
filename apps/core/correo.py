"""
Envío de correos de Trazia: avisos del flujo de trabajo y correos de la cuenta.

    avisar(usuarios, asunto, titulo, mensaje, items=(), boton=None, de_cuenta=False)

- Cada correo sale en texto y en HTML (templates/correos/aviso.txt y aviso.html).
- Los avisos del flujo respetan Perfil.recibir_avisos; los de la cuenta (`de_cuenta=True`:
  solicitud aprobada o rechazada) llegan siempre.
- Se envían cuando la transacción termina bien (on_commit): si la acción falla, no sale nada.
- Un error del servidor de correo nunca rompe la acción del usuario: se anota en el log.

La configuración (SMTP o consola) está en config/settings.py, sección "Correo".
"""

import logging

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.template.loader import render_to_string

log = logging.getLogger(__name__)


def url_absoluta(ruta):
    """Enlace completo para un correo: SITIO_URL + ruta ('/requisitos/...')."""
    return f'{settings.SITIO_URL}{ruta}'


def _quiere_avisos(usuario):
    from apps.cuentas.models import Perfil
    try:
        return usuario.perfil.recibir_avisos
    except Perfil.DoesNotExist:
        return True


def destinatarios(usuarios, de_cuenta=False, excluir=None):
    """Usuarios activos con correo, sin repetir, que aceptan avisos (salvo correos de cuenta)."""
    vistos, resultado = set(), []
    for u in usuarios:
        if (u is None or u.pk in vistos or not u.email or (excluir and u.pk == excluir.pk)
                or (not u.is_active and not de_cuenta)):
            continue
        vistos.add(u.pk)
        if de_cuenta or _quiere_avisos(u):
            resultado.append(u)
    return resultado


def _enviar(mensajes):
    for mensaje in mensajes:
        try:
            mensaje.send()
        except Exception:  # SMTP caído, credenciales malas...: la acción ya se guardó
            log.exception('No se pudo enviar el correo «%s» a %s', mensaje.subject, mensaje.to)


def avisar(usuarios, asunto, titulo, mensaje, items=(), boton=None, de_cuenta=False, excluir=None):
    """
    Envía un correo a cada usuario (uno por persona, con su nombre en el saludo).
    `items`: líneas destacadas (p. ej. requisitos); `boton`: (texto, ruta o URL).
    `excluir`: no avisar a quien hizo la acción. Devuelve cuántos correos se programaron.
    """
    lista = destinatarios(usuarios, de_cuenta=de_cuenta, excluir=excluir)
    if not lista:
        return 0
    if boton and boton[1].startswith('/'):
        boton = (boton[0], url_absoluta(boton[1]))
    mensajes = []
    for u in lista:
        contexto = {
            'nombre': u.first_name or u.get_username(), 'titulo': titulo, 'mensaje': mensaje,
            'items': list(items), 'boton_texto': boton[0] if boton else '', 'boton_url': boton[1] if boton else '',
            'de_cuenta': de_cuenta,
            'url_perfil': url_absoluta('/cuentas/perfil/'), 'plataforma': 'Trazia',
        }
        correo = EmailMultiAlternatives(
            subject=f'[Trazia] {asunto}', body=render_to_string('correos/aviso.txt', contexto), to=[u.email])
        correo.attach_alternative(render_to_string('correos/aviso.html', contexto), 'text/html')
        mensajes.append(correo)
    transaction.on_commit(lambda: _enviar(mensajes))
    return len(mensajes)
