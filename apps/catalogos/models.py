"""
Tablas maestras de catálogo. Las mantiene el Administrador y las consultan
los demás módulos.
"""

from django.db import models


class TipoFuente(models.Model):
    """Clase de texto de origen: minuta, transcripción, notas, correo."""
    nombre = models.CharField(max_length=60, unique=True)
    activo = models.BooleanField(default=True)

    class Meta:
        db_table = 'catalogos_tipo_fuente'
        verbose_name = 'tipo de fuente'
        verbose_name_plural = 'tipos de fuente'
        ordering = ['nombre']

    def __str__(self):
        return self.nombre


class ModeloLenguaje(models.Model):
    """Modelo de lenguaje (LLM) disponible para el pipeline."""
    nombre = models.CharField(max_length=60, unique=True)
    proveedor = models.CharField(max_length=60)
    identificador_api = models.CharField(max_length=80)
    # La clave de la API se guarda cifrada (apps/catalogos/cifrado.py); nunca en texto plano.
    clave_cifrada = models.TextField('Clave de la API (cifrada)', blank=True, default='', editable=False)
    activo = models.BooleanField(default=True)

    class Meta:
        db_table = 'catalogos_modelo_lenguaje'
        verbose_name = 'modelo de lenguaje'
        verbose_name_plural = 'modelos de lenguaje'
        ordering = ['nombre']

    def __str__(self):
        return self.nombre

    def clave(self):
        """La clave propia del modelo en texto plano ('' si no tiene o no se puede descifrar)."""
        from .cifrado import descifrar
        return descifrar(self.clave_cifrada)

    def guardar_clave(self, texto):
        """Cifra y asigna la clave ('' la borra). Hay que llamar a save() después."""
        from .cifrado import cifrar
        self.clave_cifrada = cifrar(texto.strip()) if texto and texto.strip() else ''

    @property
    def tiene_clave(self):
        return bool(self.clave())

    def clave_visible(self):
        """Solo el final de la clave, para reconocerla en pantalla."""
        clave = self.clave()
        return f'…{clave[-4:]}' if len(clave) > 8 else ''


class FasePipeline(models.Model):
    """Una de las 6 fases del pipeline de transformación."""
    numero = models.PositiveSmallIntegerField(unique=True)
    nombre = models.CharField(max_length=80)
    descripcion = models.TextField()
    icono = models.CharField(max_length=40, blank=True)

    class Meta:
        db_table = 'catalogos_fase_pipeline'
        verbose_name = 'fase del pipeline'
        verbose_name_plural = 'fases del pipeline'
        ordering = ['numero']

    def __str__(self):
        return f'{self.numero}. {self.nombre}'


class PatronEars(models.Model):
    """Plantilla de sintaxis EARS (ubicuo, dirigido por evento, etc.)."""
    nombre = models.CharField(max_length=60, unique=True)
    plantilla = models.CharField(max_length=255)
    ejemplo = models.CharField(max_length=255)
    activo = models.BooleanField(default=True)

    class Meta:
        db_table = 'catalogos_patron_ears'
        verbose_name = 'patrón EARS'
        verbose_name_plural = 'patrones EARS'
        ordering = ['nombre']

    def __str__(self):
        return self.nombre


class CaracteristicaCalidad(models.Model):
    """Característica de calidad de ISO/IEC 25010."""
    nombre = models.CharField(max_length=80, unique=True)

    class Meta:
        db_table = 'catalogos_caracteristica_calidad'
        verbose_name = 'característica de calidad'
        verbose_name_plural = 'características de calidad'
        ordering = ['nombre']

    def __str__(self):
        return self.nombre


class SubcaracteristicaCalidad(models.Model):
    """Subcaracterística de calidad de ISO/IEC 25010."""
    caracteristica_calidad = models.ForeignKey(
        CaracteristicaCalidad, on_delete=models.CASCADE, related_name='subcaracteristicas')
    nombre = models.CharField(max_length=80)

    class Meta:
        db_table = 'catalogos_subcaracteristica_calidad'
        verbose_name = 'subcaracterística de calidad'
        verbose_name_plural = 'subcaracterísticas de calidad'
        ordering = ['caracteristica_calidad', 'nombre']
        constraints = [
            models.UniqueConstraint(
                fields=['caracteristica_calidad', 'nombre'],
                name='catalogos_subcaracteristica_calidad_uk'),
        ]

    def __str__(self):
        return f'{self.caracteristica_calidad} / {self.nombre}'


class AlcanceFuncion(models.TextChoices):
    TODOS = 'todos', 'Todos los requisitos'
    FUNCIONALES = 'funcionales', 'Solo funcionales'
    NO_FUNCIONALES = 'no_funcionales', 'Solo no funcionales'


class FuncionRevision(models.Model):
    """
    Especialidad de un revisor (negocio, técnica, calidad, seguridad...). Cada
    función revisa los requisitos de su alcance con su propia lista de
    verificación, basada en las características de ISO/IEC/IEEE 29148.
    """
    nombre = models.CharField(max_length=60, unique=True)
    descripcion = models.TextField(blank=True)
    alcance = models.CharField(max_length=15, choices=AlcanceFuncion.choices, default=AlcanceFuncion.TODOS)
    # Con alcance «no funcionales»: si se eligen características, solo revisa esas (p. ej. Seguridad)
    caracteristicas = models.ManyToManyField(
        CaracteristicaCalidad, blank=True, related_name='funciones_revision',
        db_table='catalogos_funcion_revision_caracteristica')
    lista_verificacion = models.TextField(blank=True)  # un punto por línea
    icono = models.CharField(max_length=40, blank=True, default='bi-person-check')
    # Quien tiene esta función firma el «Aprobó» del SRS (normalmente Negocio: el interesado del cliente)
    aprueba_srs = models.BooleanField('Aprueba el SRS', default=False)
    orden = models.PositiveSmallIntegerField(default=0)
    activa = models.BooleanField(default=True)

    class Meta:
        db_table = 'catalogos_funcion_revision'
        verbose_name = 'función de revisión'
        verbose_name_plural = 'funciones de revisión'
        ordering = ['orden', 'nombre']
        constraints = [
            models.CheckConstraint(condition=models.Q(alcance__in=AlcanceFuncion.values),
                                   name='catalogos_funcion_revision_alcance_valido'),
        ]

    def __str__(self):
        return self.nombre

    def items(self):
        """Los puntos de la lista de verificación (sin líneas vacías)."""
        return [linea.strip() for linea in self.lista_verificacion.splitlines() if linea.strip()]

    def aplica_a(self, requisito):
        """¿Este requisito le corresponde a la función?"""
        from apps.requisitos.models import TipoRequisito  # import local: evita ciclo entre apps
        if self.alcance == AlcanceFuncion.FUNCIONALES:
            return requisito.tipo == TipoRequisito.FUNCIONAL
        if self.alcance == AlcanceFuncion.NO_FUNCIONALES:
            if requisito.tipo != TipoRequisito.NO_FUNCIONAL:
                return False
            caracteristicas = {c.pk for c in self.caracteristicas.all()}
            if not caracteristicas:
                return True
            sub = requisito.subcaracteristica_calidad
            return sub is not None and sub.caracteristica_calidad_id in caracteristicas
        return True


class TipoDefecto(models.Model):
    """Defecto de redacción según ISO/IEC/IEEE 29148 (ambigüedad, incompletitud, etc.)."""
    nombre = models.CharField(max_length=60, unique=True)
    descripcion = models.TextField(blank=True)

    class Meta:
        db_table = 'catalogos_tipo_defecto'
        verbose_name = 'tipo de defecto'
        verbose_name_plural = 'tipos de defecto'
        ordering = ['nombre']

    def __str__(self):
        return self.nombre


class ReglaLexica(models.Model):
    """Regla que detecta un tipo de defecto a partir de términos o patrones."""
    codigo = models.CharField(max_length=10, unique=True)
    tipo_defecto = models.ForeignKey(TipoDefecto, on_delete=models.PROTECT, related_name='reglas')
    patron = models.TextField()
    accion_sugerida = models.CharField(max_length=255)
    activa = models.BooleanField(default=True)

    class Meta:
        db_table = 'catalogos_regla_lexica'
        verbose_name = 'regla léxica'
        verbose_name_plural = 'reglas léxicas'
        ordering = ['codigo']

    def __str__(self):
        return self.codigo


class PlantillaSrs(models.Model):
    """Plantilla del documento SRS (completa, resumida)."""
    nombre = models.CharField(max_length=80, unique=True)
    descripcion = models.TextField(blank=True)
    activa = models.BooleanField(default=True)

    class Meta:
        db_table = 'catalogos_plantilla_srs'
        verbose_name = 'plantilla SRS'
        verbose_name_plural = 'plantillas SRS'
        ordering = ['nombre']

    def __str__(self):
        return self.nombre


class SeccionSrs(models.Model):
    """Sección que puede incluirse en el documento SRS."""
    numero = models.PositiveSmallIntegerField(unique=True)
    titulo = models.CharField(max_length=80)

    class Meta:
        db_table = 'catalogos_seccion_srs'
        verbose_name = 'sección del SRS'
        verbose_name_plural = 'secciones del SRS'
        ordering = ['numero']

    def __str__(self):
        return f'{self.numero}. {self.titulo}'
