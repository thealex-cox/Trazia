"""Aprobar o rechazar solicitudes de cuenta (registro con aprobación). Ver models.SolicitudCuenta."""

from django.contrib.auth.models import Group
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from apps.core import correo

from .models import EstadoSolicitud, RolSolicitado, SolicitudCuenta


class SolicitudYaResuelta(Exception):
    pass


def _administradores():
    from django.contrib.auth import get_user_model

    from .roles import ADMINISTRADOR
    return get_user_model().objects.filter(is_active=True, groups__name=ADMINISTRADOR).select_related('perfil')


def avisar_nueva(solicitud):
    """Correo a los administradores: alguien se registró y espera aprobación."""
    usuario = solicitud.usuario
    correo.avisar(
        _administradores(), f'Nueva solicitud de cuenta: {usuario.get_full_name() or usuario.email}',
        'Una persona pidió acceso a Trazia',
        f'{usuario.get_full_name() or usuario.email} se registró y espera que apruebes su cuenta.',
        items=[f'Correo: {usuario.email}', f'Organización: {solicitud.organizacion}',
               f'Pide ser: {solicitud.rol_solicitado}'] + ([f'Mensaje: {solicitud.mensaje}'] if solicitud.mensaje else []),
        boton=('Revisar la solicitud', f'{reverse("cuentas:usuarios")}#solicitudes'))


def pendientes():
    return SolicitudCuenta.objects.filter(estado=EstadoSolicitud.PENDIENTE).select_related('usuario')


def _resolver(solicitud, admin, estado):
    if solicitud.estado != EstadoSolicitud.PENDIENTE:
        raise SolicitudYaResuelta(f'La solicitud de {solicitud.usuario.email} ya fue {solicitud.get_estado_display().lower()}.')
    solicitud.estado = estado
    solicitud.resuelta_por = admin
    solicitud.resuelta_en = timezone.now()


@transaction.atomic
def aprobar(solicitud, admin, rol):
    if rol not in RolSolicitado.values:  # por aquí nunca se crea un administrador
        raise ValueError('Rol no válido.')
    _resolver(solicitud, admin, EstadoSolicitud.APROBADA)
    solicitud.save()
    usuario = solicitud.usuario
    usuario.is_active = True
    usuario.save(update_fields=['is_active'])
    usuario.groups.set([Group.objects.get_or_create(name=rol)[0]])
    correo.avisar(
        [usuario], 'Tu cuenta fue aprobada', 'Ya puedes entrar a Trazia',
        f'El administrador aprobó tu solicitud. Entras como {rol}, con tu correo o tu usuario '
        f'«{usuario.username}» y la contraseña que elegiste al registrarte.',
        boton=('Iniciar sesión', reverse('cuentas:login')), de_cuenta=True)


@transaction.atomic
def rechazar(solicitud, admin, motivo):
    _resolver(solicitud, admin, EstadoSolicitud.RECHAZADA)
    solicitud.motivo_rechazo = (motivo or '').strip()[:255]
    solicitud.save()
    correo.avisar(
        [solicitud.usuario], 'Tu solicitud de cuenta no fue aprobada', 'Tu solicitud de cuenta no fue aprobada',
        'El administrador revisó tu solicitud y no la aprobó.'
        + (f'\nMotivo: {solicitud.motivo_rechazo}' if solicitud.motivo_rechazo else '')
        + '\n\nSi crees que es un error, comunícate con quien administra la plataforma en tu organización.',
        de_cuenta=True)
