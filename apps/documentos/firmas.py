"""
Firmas del SRS: bloque Elaboró / Revisó / Aprobó de cada versión definitiva.

Puestos (se calculan con el equipo actual del proyecto):
    Elaboró  el analista líder.
    Revisó   uno por cada función de revisión del equipo (Técnica, Calidad...), salvo la que aprueba.
    Aprobó   la función marcada como «aprueba el SRS» en el catálogo (Negocio: el interesado del
             cliente); si el equipo no la tiene, el revisor general o cualquier revisor.
Orden: primero elaboró, luego las revisiones (en cualquier orden) y al final aprobó.

Dos formas de firmar:
1. Firma electrónica en Trazia (obligatoria): la persona confirma su contraseña. Queda la
   huella SHA-256 del PDF que firmó, la fecha, la hora y la IP. Cuando firma el último puesto
   se genera el «PDF firmado»: el mismo contenido con el bloque de firmas completo, la huella
   y un código QR que lleva a la página pública de verificación.
2. Firma digital con certificado .p12 (opcional, apps/documentos/certificado.py): sobre el
   PDF firmado, una vez completas las firmas electrónicas.
"""

import hashlib
import secrets
from dataclasses import dataclass, field

from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

from apps.core.actividad import registrar

from .models import Exportacion, FirmaSrs, FormatoExportacion, MetodoFirma, TipoFirma


class ErrorFirma(Exception):
    pass


@dataclass
class Puesto:
    clave: str
    tipo: str
    cargo: str
    elegibles: list = field(default_factory=list)   # usuarios que pueden firmar este puesto
    firma: FirmaSrs = None                           # firma electrónica (si ya firmó)
    certificado: FirmaSrs = None                     # firma digital con certificado (si la hay)

    @property
    def nombre_tipo(self):
        return TipoFirma(self.tipo).label


def huella(contenido):
    """SHA-256 en hexadecimal."""
    return hashlib.sha256(contenido).hexdigest()


def nuevo_codigo():
    """Código de verificación corto y difícil de adivinar (va en el QR)."""
    return secrets.token_hex(6).upper()


def puestos(version):
    """Los puestos del bloque de firmas, en orden, con su firma si ya la tienen."""
    from apps.proyectos.models import RolMiembro  # import local: evita ciclo entre apps
    miembros = list(version.proyecto.proyectomiembro_set.select_related('usuario', 'funcion_revision')
                    .order_by('funcion_revision__orden', 'pk'))
    analistas = [m for m in miembros if m.rol_en_proyecto == RolMiembro.ANALISTA]
    revisores = [m for m in miembros if m.rol_en_proyecto == RolMiembro.REVISOR]
    lideres = [m for m in analistas if m.es_lider] or analistas

    grupos = {}
    for m in revisores:
        clave = f'reviso:{m.funcion_revision_id or "general"}'
        grupos.setdefault(clave, {'funcion': m.funcion_revision, 'usuarios': []})['usuarios'].append(m.usuario)
    aprobador = (next((c for c, g in grupos.items() if g['funcion'] and g['funcion'].aprueba_srs), None)
                 or ('reviso:general' if 'reviso:general' in grupos else None))

    lista = [Puesto('elaboro', TipoFirma.ELABORO, 'Analista líder', [m.usuario for m in lideres])]
    for clave, grupo in grupos.items():
        if clave != aprobador:
            nombre = grupo['funcion'].nombre if grupo['funcion'] else 'General'
            lista.append(Puesto(clave, TipoFirma.REVISO, f'Revisor · {nombre}', grupo['usuarios']))
    if aprobador:
        nombre = grupos[aprobador]['funcion'].nombre if grupos[aprobador]['funcion'] else 'General'
        lista.append(Puesto('aprobo', TipoFirma.APROBO, f'Revisor · {nombre} (aprobación)',
                            grupos[aprobador]['usuarios']))
    else:
        lista.append(Puesto('aprobo', TipoFirma.APROBO, 'Revisor (aprobación)', [m.usuario for m in revisores]))

    # Firmas ya hechas; las de puestos que ya no existen (cambió el equipo) se muestran igual
    firmas = list(version.firmas.select_related('usuario'))
    por_clave = {p.clave: p for p in lista}
    for f in firmas:
        if f.puesto not in por_clave:  # «aprobó» siempre existe: el puesto huérfano va antes de él
            por_clave[f.puesto] = Puesto(f.puesto, f.tipo, f.cargo)
            lista.insert(len(lista) - 1, por_clave[f.puesto])
        destino = por_clave[f.puesto]
        if f.metodo == MetodoFirma.ELECTRONICA:
            destino.firma = f
        else:
            destino.certificado = f
    return lista


def completa(version, lista=None):
    lista = lista if lista is not None else puestos(version)
    return all(p.firma for p in lista)


def puesto_de(version, usuario, lista=None):
    """
    (puesto que le toca firmar a `usuario`, motivo por el que todavía no puede).
    Devuelve (None, '') si no le corresponde firmar nada.
    """
    if version.es_borrador:
        return None, ''
    lista = lista if lista is not None else puestos(version)
    for p in lista:
        if p.firma or not any(u.pk == usuario.pk for u in p.elegibles):
            continue
        if p.tipo == TipoFirma.REVISO and not _firmado(lista, TipoFirma.ELABORO):
            return p, 'Primero debe firmar quien elaboró el documento.'
        if p.tipo == TipoFirma.APROBO and not all(x.firma for x in lista if x.tipo != TipoFirma.APROBO):
            return p, 'Se aprueba al final: faltan las firmas de elaboración y revisión.'
        return p, ''
    return None, ''


def _firmado(lista, tipo):
    return all(p.firma for p in lista if p.tipo == tipo)


def filas_de_firma(lista):
    """Filas del bloque de firmas del documento: tipo, nombre, cargo y constancia de la firma."""
    filas = []
    for p in lista:
        if p.firma:
            constancia = (f'Firmado electrónicamente el '
                          f'{timezone.localtime(p.firma.firmado_en):%d/%m/%Y %H:%M}')
            filas.append([p.nombre_tipo, p.firma.usuario.get_full_name() or p.firma.usuario.username,
                          p.firma.cargo, constancia])
        else:
            nombres = ', '.join(u.get_full_name() or u.username for u in p.elegibles) or '—'
            filas.append([p.nombre_tipo, nombres, p.cargo, 'Pendiente'])
    return filas


def pdf_original(version):
    exportacion = version.exportaciones.filter(formato=FormatoExportacion.PDF).first()
    if exportacion is None:
        raise ErrorFirma('La versión no tiene su PDF.')
    with exportacion.archivo.open('rb') as archivo:
        return archivo.read()


@transaction.atomic
def firmar(version, usuario, clave, ip=None, url_verificacion=None):
    """
    Firma electrónica del puesto que le toca a `usuario`. Si con ella se
    completan las firmas, se genera el PDF firmado. Devuelve la FirmaSrs.
    """
    if version.es_borrador:
        raise ErrorFirma('Solo se firman versiones definitivas (con todos los requisitos aprobados).')
    if not clave or not usuario.check_password(clave):
        raise ErrorFirma('La contraseña no es correcta: la firma no se registró.')
    lista = puestos(version)
    puesto, motivo = puesto_de(version, usuario, lista)
    if puesto is None:
        raise ErrorFirma('No te corresponde firmar esta versión o ya la firmaste.')
    if motivo:
        raise ErrorFirma(motivo)
    if not version.hash_pdf:
        version.hash_pdf = huella(pdf_original(version))
        version.save(update_fields=['hash_pdf'])
    firma = FirmaSrs.objects.create(
        version_srs=version, puesto=puesto.clave, tipo=puesto.tipo, cargo=puesto.cargo, usuario=usuario,
        metodo=MetodoFirma.ELECTRONICA, hash_documento=version.hash_pdf, ip=ip)
    registrar(usuario, version.proyecto, 'firmar_srs',
              f'Firmó la versión {version.numero_version} del SRS ({puesto.nombre_tipo} · {puesto.cargo})')
    if puesto.tipo == TipoFirma.APROBO:
        from . import versiones  # import local: versiones usa este módulo
        versiones.aprobar(version, usuario)
    if completa(version):
        generar_pdf_firmado(version, usuario, url_verificacion)
    return firma


def generar_pdf_firmado(version, usuario, url_verificacion=None):
    """Vuelve a dibujar el contenido guardado de la versión con el bloque de firmas completo."""
    from . import exportar, srs
    if not version.contenido:
        raise ErrorFirma('Esta versión se generó antes de las firmas: genera una versión nueva para firmarla.')
    documento = srs.desde_dict(version.contenido)
    documento.firmas = filas_de_firma(puestos(version))
    documento.verificacion = {'codigo': version.codigo_verificacion, 'url': url_verificacion or '',
                              'hash': version.hash_pdf}
    contenido = exportar.exportar_pdf(documento)
    exportacion = version.exportaciones.filter(formato=FormatoExportacion.FIRMADO).first() or Exportacion(
        version_srs=version, formato=FormatoExportacion.FIRMADO, exportado_por=usuario)
    if exportacion.archivo:
        exportacion.archivo.delete(save=False)
    exportacion.archivo.save(f'{version.proyecto.codigo}_SRS_v{version.numero_version}_firmado.pdf',
                             ContentFile(contenido), save=False)
    exportacion.save()
    return exportacion
