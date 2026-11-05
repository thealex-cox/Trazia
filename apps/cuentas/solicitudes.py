"""Aprobar o rechazar solicitudes de cuenta (registro con aprobación). Ver models.SolicitudCuenta."""

from django.contrib.auth.models import Group
from django.db import transaction
from django.utils import timezone

from .models import EstadoSolicitud, RolSolicitado, SolicitudCuenta


class SolicitudYaResuelta(Exception):
    pass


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


@transaction.atomic
def rechazar(solicitud, admin, motivo):
    _resolver(solicitud, admin, EstadoSolicitud.RECHAZADA)
    solicitud.motivo_rechazo = (motivo or '').strip()[:255]
    solicitud.save()
