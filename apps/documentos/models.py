"""
Documento SRS: versiones compiladas del proyecto y sus exportaciones.
"""

from django.conf import settings
from django.db import models

from apps.core.opciones import restriccion_opciones


class VersionSrs(models.Model):
    """Versión compilada del SRS de un proyecto (fase 6)."""
    proyecto = models.ForeignKey('proyectos.Proyecto', on_delete=models.CASCADE, related_name='versiones_srs')
    plantilla_srs = models.ForeignKey('catalogos.PlantillaSrs', on_delete=models.PROTECT, related_name='versiones')
    numero_version = models.CharField(max_length=10)
    es_borrador = models.BooleanField(default=True)
    secciones = models.ManyToManyField(
        'catalogos.SeccionSrs', through='VersionSrsSeccion', related_name='versiones')
    requisitos = models.ManyToManyField(
        'requisitos.Requisito', through='VersionSrsRequisito', related_name='versiones_srs')
    generado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='srs_generados')
    generado_en = models.DateTimeField(auto_now_add=True)
    aprobado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        null=True, blank=True, related_name='srs_aprobados')
    aprobado_en = models.DateTimeField(null=True, blank=True)
    # Para verificar el documento: código público (va en el QR) y huella SHA-256 del PDF original
    codigo_verificacion = models.CharField(max_length=16, unique=True, null=True, blank=True)
    hash_pdf = models.CharField(max_length=64, blank=True)
    # Estructura del documento al generarlo (srs.a_dict): el PDF firmado se dibuja con este mismo contenido
    contenido = models.JSONField(null=True, blank=True)

    class Meta:
        db_table = 'documentos_version_srs'
        verbose_name = 'versión del SRS'
        verbose_name_plural = 'versiones del SRS'
        ordering = ['proyecto', '-generado_en']
        constraints = [
            models.UniqueConstraint(fields=['proyecto', 'numero_version'], name='documentos_version_srs_uk'),
        ]

    def __str__(self):
        return f'SRS {self.proyecto.codigo} v{self.numero_version}'


class VersionSrsSeccion(models.Model):
    """Tabla intermedia versión del SRS ↔ sección incluida."""
    version_srs = models.ForeignKey(VersionSrs, on_delete=models.CASCADE)
    seccion_srs = models.ForeignKey('catalogos.SeccionSrs', on_delete=models.PROTECT)

    class Meta:
        db_table = 'documentos_version_srs_seccion'
        verbose_name = 'sección de la versión'
        verbose_name_plural = 'secciones de la versión'
        constraints = [
            models.UniqueConstraint(
                fields=['version_srs', 'seccion_srs'], name='documentos_version_srs_seccion_uk'),
        ]


class VersionSrsRequisito(models.Model):
    """Tabla intermedia versión del SRS ↔ requisito incluido."""
    version_srs = models.ForeignKey(VersionSrs, on_delete=models.CASCADE)
    requisito = models.ForeignKey('requisitos.Requisito', on_delete=models.CASCADE)

    class Meta:
        db_table = 'documentos_version_srs_requisito'
        verbose_name = 'requisito de la versión'
        verbose_name_plural = 'requisitos de la versión'
        constraints = [
            models.UniqueConstraint(
                fields=['version_srs', 'requisito'], name='documentos_version_srs_requisito_uk'),
        ]


class FormatoExportacion(models.TextChoices):
    DOCX = 'docx', 'DOCX'
    PDF = 'pdf', 'PDF'
    FIRMADO = 'firmado', 'PDF firmado'


class Exportacion(models.Model):
    """Archivo generado a partir de una versión del SRS."""

    version_srs = models.ForeignKey(VersionSrs, on_delete=models.CASCADE, related_name='exportaciones')
    formato = models.CharField(max_length=10, choices=FormatoExportacion.choices)
    archivo = models.FileField(upload_to='srs/')
    exportado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='exportaciones_srs')
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'documentos_exportacion'
        verbose_name = 'exportación'
        verbose_name_plural = 'exportaciones'
        ordering = ['-creado_en']
        constraints = [
            restriccion_opciones('documentos_exportacion', 'formato', FormatoExportacion),
        ]

    def __str__(self):
        return f'{self.version_srs} ({self.get_formato_display()})'


class TipoFirma(models.TextChoices):
    ELABORO = 'elaboro', 'Elaboró'
    REVISO = 'reviso', 'Revisó'
    APROBO = 'aprobo', 'Aprobó'


class MetodoFirma(models.TextChoices):
    ELECTRONICA = 'electronica', 'Firma electrónica (Trazia)'
    CERTIFICADO = 'certificado', 'Firma digital con certificado'


class FirmaSrs(models.Model):
    """
    Firma de una versión definitiva del SRS. Cada «puesto» del bloque de firmas
    (elaboró, revisó por cada función, aprobó) se firma una vez de forma
    electrónica en Trazia y, opcionalmente, otra vez con certificado digital.
    """
    version_srs = models.ForeignKey(VersionSrs, on_delete=models.CASCADE, related_name='firmas')
    # Clave del puesto: 'elaboro', 'aprobo' o 'reviso:<id de la función>' ('reviso:general' sin función)
    puesto = models.CharField(max_length=30)
    tipo = models.CharField(max_length=10, choices=TipoFirma.choices)
    cargo = models.CharField(max_length=120)            # copia de cómo firmó: «Analista líder», «Revisor · Calidad»
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='firmas_srs')
    metodo = models.CharField(max_length=12, choices=MetodoFirma.choices, default=MetodoFirma.ELECTRONICA)
    hash_documento = models.CharField(max_length=64)    # huella SHA-256 del PDF que se firmó
    ip = models.GenericIPAddressField(null=True, blank=True)
    # Solo para la firma con certificado (.p12): datos del certificado usado
    certificado_titular = models.CharField(max_length=255, blank=True)
    certificado_emisor = models.CharField(max_length=255, blank=True)
    certificado_serie = models.CharField(max_length=80, blank=True)
    firmado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'documentos_firma_srs'
        verbose_name = 'firma del SRS'
        verbose_name_plural = 'firmas del SRS'
        ordering = ['firmado_en', 'pk']
        constraints = [
            models.UniqueConstraint(fields=['version_srs', 'puesto', 'metodo'], name='documentos_firma_srs_uk'),
            restriccion_opciones('documentos_firma_srs', 'tipo', TipoFirma),
            restriccion_opciones('documentos_firma_srs', 'metodo', MetodoFirma),
        ]

    def __str__(self):
        return f'{self.get_tipo_display()} · {self.usuario} · {self.version_srs}'
