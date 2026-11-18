"""
Firma digital del PDF firmado con un certificado .p12 / .pfx (p. ej. el de
firma electrónica de Ecuador que se usa con FirmaEC).

- Se firma el PDF firmado (con todas las firmas electrónicas ya registradas) de
  forma incremental (PAdES): cada firma nueva se agrega sin invalidar las anteriores.
- El archivo .p12 y su clave se usan solo en memoria: nunca se guardan.
- Necesita la librería pyHanko (pip install pyHanko). Sin ella, la opción
  muestra un aviso y el resto de Trazia funciona igual.
"""

import io
import os
import tempfile

from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

from apps.core.actividad import registrar

from .firmas import ErrorFirma, completa, huella, puestos
from .models import FirmaSrs, FormatoExportacion, MetodoFirma

TAMANO_MAXIMO = 64 * 1024  # un .p12 pesa unos pocos KB


def disponible():
    try:
        import pyhanko  # noqa: F401
        return True
    except ImportError:
        return False


def _cargar_firmante(datos, clave):
    from pyhanko.sign import signers
    clave = clave.encode() if clave else None
    try:
        if hasattr(signers.SimpleSigner, 'load_pkcs12_data'):
            firmante = signers.SimpleSigner.load_pkcs12_data(datos, other_certs=None, passphrase=clave)
        else:  # versiones antiguas de pyHanko solo leen desde un archivo
            descriptor, ruta = tempfile.mkstemp(suffix='.p12')
            try:
                with os.fdopen(descriptor, 'wb') as archivo:
                    archivo.write(datos)
                firmante = signers.SimpleSigner.load_pkcs12(ruta, passphrase=clave)
            finally:
                os.remove(ruta)
    except Exception:  # clave incorrecta o archivo dañado: pyHanko lanza distintos errores según la versión
        firmante = None
    if firmante is None:
        raise ErrorFirma('No se pudo abrir el certificado: revisa el archivo .p12 y su contraseña.')
    return firmante


def _datos_certificado(certificado):
    vigencia = certificado['tbs_certificate']['validity']
    return {
        'titular': certificado.subject.human_friendly[:255],
        'emisor': certificado.issuer.human_friendly[:255],
        'serie': format(certificado.serial_number, 'X')[:80],
        'desde': vigencia['not_before'].native,
        'hasta': vigencia['not_after'].native,
    }


@transaction.atomic
def firmar_con_certificado(version, usuario, archivo_p12, clave, ip=None):
    """Agrega la firma digital de `usuario` (con su puesto del bloque de firmas) al PDF firmado."""
    if not disponible():
        raise ErrorFirma('La firma con certificado no está instalada en este servidor (falta la librería pyHanko).')
    lista = puestos(version)
    if not completa(version, lista):
        raise ErrorFirma('Primero deben registrarse todas las firmas electrónicas de la versión.')
    puesto = next((p for p in lista if p.firma and p.firma.usuario_id == usuario.pk and not p.certificado), None)
    if puesto is None:
        raise ErrorFirma('Solo firman con certificado quienes firmaron electrónicamente esta versión, una vez cada uno.')
    if archivo_p12 is None or archivo_p12.size > TAMANO_MAXIMO:
        raise ErrorFirma('Sube tu certificado (.p12 o .pfx).')

    firmante = _cargar_firmante(archivo_p12.read(), clave)
    datos = _datos_certificado(firmante.signing_cert)
    ahora = timezone.now()
    if not (datos['desde'] <= ahora <= datos['hasta']):
        raise ErrorFirma(f'El certificado no está vigente (válido hasta {datos["hasta"]:%d/%m/%Y}).')

    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    from pyhanko.sign import signers
    exportacion = version.exportaciones.get(formato=FormatoExportacion.FIRMADO)
    with exportacion.archivo.open('rb') as archivo:
        pdf = archivo.read()
    numero = version.firmas.filter(metodo=MetodoFirma.CERTIFICADO).count() + 1
    metadatos = signers.PdfSignatureMetadata(
        field_name=f'Firma{numero}', reason=f'{puesto.nombre_tipo} · {puesto.cargo}',
        location='Ecuador', name=usuario.get_full_name() or usuario.username)
    firmado = signers.sign_pdf(IncrementalPdfFileWriter(io.BytesIO(pdf), strict=False), metadatos,
                               signer=firmante).getvalue()

    nombre = os.path.basename(exportacion.archivo.name)
    exportacion.archivo.delete(save=False)
    exportacion.archivo.save(nombre, ContentFile(firmado), save=True)
    firma = FirmaSrs.objects.create(
        version_srs=version, puesto=puesto.clave, tipo=puesto.tipo, cargo=puesto.cargo, usuario=usuario,
        metodo=MetodoFirma.CERTIFICADO, hash_documento=huella(pdf), ip=ip,
        certificado_titular=datos['titular'], certificado_emisor=datos['emisor'],
        certificado_serie=datos['serie'])
    registrar(usuario, version.proyecto, 'firmar_srs',
              f'Firmó con certificado digital la versión {version.numero_version} del SRS ({puesto.nombre_tipo})')
    return firma
