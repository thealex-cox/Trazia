"""
Requisitos obtenidos por el pipeline: fragmentos de origen (trazabilidad),
requisito normalizado, sugerencias EARS, defectos y criterios de aceptación.
"""

from django.conf import settings
from django.db import models

from apps.core.opciones import EstadoFlujo, restriccion_opciones


class FragmentoOrigen(models.Model):
    """Enunciado candidato extraído de una fuente de texto (fase 1)."""
    fuente_texto = models.ForeignKey('proyectos.FuenteTexto', on_delete=models.CASCADE, related_name='fragmentos')
    ejecucion_pipeline = models.ForeignKey(
        'proyectos.EjecucionPipeline', on_delete=models.CASCADE, related_name='fragmentos')
    texto = models.TextField()
    posicion_inicio = models.PositiveIntegerField()
    posicion_fin = models.PositiveIntegerField()
    es_ruido = models.BooleanField(default=False)

    class Meta:
        db_table = 'requisitos_fragmento_origen'
        verbose_name = 'fragmento de origen'
        verbose_name_plural = 'fragmentos de origen'
        ordering = ['fuente_texto', 'posicion_inicio']

    def __str__(self):
        return self.texto[:60]


class TipoRequisito(models.TextChoices):
    FUNCIONAL = 'funcional', 'Funcional'
    NO_FUNCIONAL = 'no_funcional', 'No funcional'


class Prioridad(models.TextChoices):
    MUST = 'must', 'Must'
    SHOULD = 'should', 'Should'
    COULD = 'could', 'Could'
    WONT = 'wont', "Won't"


class Riesgo(models.TextChoices):
    ALTO = 'alto', 'Alto'
    MEDIO = 'medio', 'Medio'
    BAJO = 'bajo', 'Bajo'


class Dificultad(models.TextChoices):
    ALTA = 'alta', 'Alta'
    MEDIA = 'media', 'Media'
    BAJA = 'baja', 'Baja'


class Requisito(models.Model):
    """
    Requisito del proyecto. La clasificación, el patrón EARS, el módulo y la
    prioridad se completan a medida que avanzan las fases del pipeline, por eso
    admiten valor vacío.

    Justificación, riesgo, dificultad y dependencias son atributos de ISO/IEC/IEEE
    29148 (5.2.8): los completa el analista (o «Sugerir con IA») y salen en la
    ficha del requisito en el SRS.
    """

    proyecto = models.ForeignKey('proyectos.Proyecto', on_delete=models.CASCADE, related_name='requisitos')
    codigo = models.CharField(max_length=12)
    tipo = models.CharField(max_length=12, choices=TipoRequisito.choices)
    modulo = models.ForeignKey(
        'proyectos.Modulo', on_delete=models.PROTECT, null=True, blank=True, related_name='requisitos')
    subcaracteristica_calidad = models.ForeignKey(
        'catalogos.SubcaracteristicaCalidad', on_delete=models.PROTECT,
        null=True, blank=True, related_name='requisitos')
    patron_ears = models.ForeignKey(
        'catalogos.PatronEars', on_delete=models.PROTECT, null=True, blank=True, related_name='requisitos')
    actor = models.ForeignKey(
        'proyectos.Actor', on_delete=models.PROTECT, null=True, blank=True, related_name='requisitos')
    accion = models.CharField(max_length=80, blank=True)
    objeto = models.CharField(max_length=120, blank=True)
    condicion = models.CharField(max_length=200, blank=True)
    enunciado_final = models.TextField(blank=True)
    prioridad = models.CharField(max_length=6, choices=Prioridad.choices, blank=True)
    # Atributos de ISO/IEC/IEEE 29148 (5.2.8)
    justificacion = models.TextField('Justificación', blank=True)  # por qué existe el requisito
    riesgo = models.CharField(max_length=5, choices=Riesgo.choices, blank=True)
    dificultad = models.CharField(max_length=5, choices=Dificultad.choices, blank=True)
    dependencias = models.ManyToManyField(  # requisitos del mismo proyecto que deben existir antes que este
        'self', symmetrical=False, blank=True, related_name='dependientes',
        db_table='requisitos_requisito_dependencia')
    estado = models.CharField(max_length=12, choices=EstadoFlujo.choices, default=EstadoFlujo.BORRADOR)
    # Sube cada vez que se envía a revisión: solo cuentan los dictámenes de la ronda actual
    ronda_revision = models.PositiveSmallIntegerField(default=0)
    fragmentos = models.ManyToManyField(
        FragmentoOrigen, through='RequisitoFragmento', related_name='requisitos')
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'requisitos_requisito'
        ordering = ['proyecto', 'codigo']
        constraints = [
            models.UniqueConstraint(fields=['proyecto', 'codigo'], name='requisitos_requisito_uk'),
            restriccion_opciones('requisitos_requisito', 'tipo', TipoRequisito),
            restriccion_opciones('requisitos_requisito', 'prioridad', Prioridad, opcional=True),
            restriccion_opciones('requisitos_requisito', 'riesgo', Riesgo, opcional=True),
            restriccion_opciones('requisitos_requisito', 'dificultad', Dificultad, opcional=True),
            restriccion_opciones('requisitos_requisito', 'estado', EstadoFlujo),
        ]

    def __str__(self):
        return self.codigo


class RequisitoFragmento(models.Model):
    """Tabla intermedia requisito ↔ fragmento de origen (matriz de trazabilidad)."""
    requisito = models.ForeignKey(Requisito, on_delete=models.CASCADE)
    fragmento_origen = models.ForeignKey(FragmentoOrigen, on_delete=models.CASCADE)

    class Meta:
        db_table = 'requisitos_requisito_fragmento'
        verbose_name = 'traza requisito–fragmento'
        verbose_name_plural = 'trazas requisito–fragmento'
        constraints = [
            models.UniqueConstraint(
                fields=['requisito', 'fragmento_origen'], name='requisitos_requisito_fragmento_uk'),
        ]


class DecisionSugerencia(models.TextChoices):
    PENDIENTE = 'pendiente', 'Pendiente'
    ACEPTADA = 'aceptada', 'Aceptada'
    EDITADA = 'editada', 'Editada'
    RECHAZADA = 'rechazada', 'Rechazada'


class SugerenciaEars(models.Model):
    """Reescritura EARS propuesta por el sistema y la decisión del analista (human-in-the-loop)."""

    requisito = models.ForeignKey(Requisito, on_delete=models.CASCADE, related_name='sugerencias')
    modelo_lenguaje = models.ForeignKey(
        'catalogos.ModeloLenguaje', on_delete=models.PROTECT, related_name='sugerencias')
    texto = models.TextField()
    decision = models.CharField(
        max_length=10, choices=DecisionSugerencia.choices, default=DecisionSugerencia.PENDIENTE)
    decidido_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        null=True, blank=True, related_name='sugerencias_decididas')
    creado_en = models.DateTimeField(auto_now_add=True)
    decidido_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'requisitos_sugerencia_ears'
        verbose_name = 'sugerencia EARS'
        verbose_name_plural = 'sugerencias EARS'
        ordering = ['-creado_en']
        constraints = [
            restriccion_opciones('requisitos_sugerencia_ears', 'decision', DecisionSugerencia),
        ]

    def __str__(self):
        return f'Sugerencia para {self.requisito}'


class Severidad(models.TextChoices):
    ALTA = 'alta', 'Alta'
    MEDIA = 'media', 'Media'
    BAJA = 'baja', 'Baja'


class Defecto(models.Model):
    """Defecto de redacción detectado en el texto de origen de un requisito (fase 3)."""

    requisito = models.ForeignKey(Requisito, on_delete=models.CASCADE, related_name='defectos')
    tipo_defecto = models.ForeignKey('catalogos.TipoDefecto', on_delete=models.PROTECT, related_name='defectos')
    # Vacío cuando el defecto lo detectó el modelo de lenguaje y no una regla
    regla_lexica = models.ForeignKey(
        'catalogos.ReglaLexica', on_delete=models.PROTECT, null=True, blank=True, related_name='defectos')
    termino = models.CharField(max_length=150)
    detalle = models.TextField()
    severidad = models.CharField(max_length=6, choices=Severidad.choices)
    resuelto = models.BooleanField(default=False)

    class Meta:
        db_table = 'requisitos_defecto'
        constraints = [
            restriccion_opciones('requisitos_defecto', 'severidad', Severidad),
        ]

    def __str__(self):
        return f'{self.tipo_defecto} en «{self.termino}»'


class CriterioAceptacion(models.Model):
    """Criterio de aceptación en formato Given-When-Then."""
    requisito = models.ForeignKey(Requisito, on_delete=models.CASCADE, related_name='criterios')
    orden = models.PositiveSmallIntegerField(default=1)
    dado = models.TextField()
    cuando = models.TextField()
    entonces = models.TextField()

    class Meta:
        db_table = 'requisitos_criterio_aceptacion'
        verbose_name = 'criterio de aceptación'
        verbose_name_plural = 'criterios de aceptación'
        ordering = ['requisito', 'orden']
        constraints = [
            models.UniqueConstraint(fields=['requisito', 'orden'], name='requisitos_criterio_aceptacion_uk'),
        ]

    def __str__(self):
        return f'{self.requisito} · criterio {self.orden}'


class VersionRequisito(models.Model):
    """
    Historial de cambios (control de cambios, ISO/IEC/IEEE 29148): una foto del requisito
    cada vez que alguien lo modifica. `datos` guarda los valores tal como se leían en ese
    momento (con nombres, no ids), así la historia no cambia si después se edita un catálogo.
    Se crea desde apps/requisitos/historial.py; nadie la edita.
    """
    requisito = models.ForeignKey(Requisito, on_delete=models.CASCADE, related_name='versiones')
    numero = models.PositiveIntegerField()
    ronda_revision = models.PositiveSmallIntegerField(default=0)
    autor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                              related_name='versiones_requisito')
    accion = models.CharField(max_length=60)
    motivo = models.CharField(max_length=255)
    datos = models.JSONField()
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'requisitos_version'
        verbose_name = 'versión de requisito'
        verbose_name_plural = 'versiones de requisito'
        ordering = ['requisito', '-numero']
        constraints = [
            models.UniqueConstraint(fields=['requisito', 'numero'], name='requisitos_version_uk'),
        ]

    def __str__(self):
        return f'{self.requisito} v{self.numero}'
