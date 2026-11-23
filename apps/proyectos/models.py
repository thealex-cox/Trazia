"""
Proyectos de especificación: sus maestras (cliente, equipo, módulos, actores,
glosario) y las transacciones de ingesta de texto y ejecución del pipeline.
"""

from django.conf import settings
from django.db import models, transaction
from django.db.models import F, Q
from django.utils import timezone

from apps.core.opciones import EstadoEjecucion, EstadoFlujo, restriccion_opciones


# --- Maestras ---

class Cliente(models.Model):
    """Organización para la que se especifica el sistema."""
    nombre = models.CharField(max_length=120, unique=True)
    correo_contacto = models.EmailField(blank=True)
    activo = models.BooleanField(default=True)

    class Meta:
        db_table = 'proyectos_cliente'
        ordering = ['nombre']

    def __str__(self):
        return self.nombre


class SituacionProyecto(models.TextChoices):
    """
    Situación en el tiempo. No se guarda: se calcula con las fechas y el día de
    hoy, así nunca queda desactualizada.
    """
    PLANIFICADO = 'planificado', 'Planificado'
    EN_CURSO = 'en_curso', 'En curso'
    ATRASADO = 'atrasado', 'Atrasado'
    FINALIZADO = 'finalizado', 'Finalizado'


def filtro_situacion(situacion, hoy=None):
    """Condición Q equivalente a Proyecto.situacion, para filtrar en la base de datos."""
    hoy = hoy or timezone.localdate()
    abierto = Q(fecha_cierre__isnull=True)
    iniciado = abierto & Q(fecha_inicio__lte=hoy)
    return {
        SituacionProyecto.FINALIZADO: Q(fecha_cierre__isnull=False),
        SituacionProyecto.PLANIFICADO: abierto & Q(fecha_inicio__gt=hoy),
        SituacionProyecto.ATRASADO: iniciado & Q(fecha_fin_estimada__lt=hoy),
        SituacionProyecto.EN_CURSO: iniciado & (Q(fecha_fin_estimada__isnull=True)
                                                | Q(fecha_fin_estimada__gte=hoy)),
    }[situacion]


class Proyecto(models.Model):
    codigo = models.CharField(max_length=12, unique=True)
    nombre = models.CharField(max_length=150)
    descripcion = models.TextField(blank=True)
    cliente = models.ForeignKey(Cliente, on_delete=models.PROTECT, related_name='proyectos')
    estado = models.CharField(max_length=12, choices=EstadoFlujo.choices, default=EstadoFlujo.BORRADOR)
    fecha_inicio = models.DateField(default=timezone.localdate)
    fecha_fin_estimada = models.DateField(null=True, blank=True)
    # La pone el sistema al aprobarse el SRS definitivo; se borra si se genera otra versión
    fecha_cierre = models.DateField(null=True, blank=True)
    # Último número entregado a un texto del proyecto (FuenteTexto.numero); nunca baja, ni al borrar textos
    ultimo_numero_fuente = models.PositiveIntegerField(default=0, editable=False)
    miembros = models.ManyToManyField(
        settings.AUTH_USER_MODEL, through='ProyectoMiembro', related_name='proyectos')
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='proyectos_creados')
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'proyectos_proyecto'
        ordering = ['codigo']
        constraints = [
            restriccion_opciones('proyectos_proyecto', 'estado', EstadoFlujo),
            models.CheckConstraint(
                condition=Q(fecha_fin_estimada__isnull=True) | Q(fecha_fin_estimada__gte=F('fecha_inicio')),
                name='proyectos_proyecto_fechas_validas'),
        ]

    def __str__(self):
        return f'{self.codigo} – {self.nombre}'

    @property
    def situacion(self):
        hoy = timezone.localdate()
        if self.fecha_cierre:
            return SituacionProyecto.FINALIZADO
        if self.fecha_inicio > hoy:
            return SituacionProyecto.PLANIFICADO
        if self.fecha_fin_estimada and self.fecha_fin_estimada < hoy:
            return SituacionProyecto.ATRASADO
        return SituacionProyecto.EN_CURSO

    def get_situacion_display(self):
        return self.situacion.label

    @property
    def dias_restantes(self):
        """Días hasta la fecha fin estimada (negativo si ya pasó); None si no aplica."""
        if self.fecha_cierre or not self.fecha_fin_estimada:
            return None
        return (self.fecha_fin_estimada - timezone.localdate()).days

    @property
    def dias_atraso(self):
        dias = self.dias_restantes
        return -dias if dias is not None and dias < 0 else 0


class RolMiembro(models.TextChoices):
    ANALISTA = 'analista', 'Analista de requisitos'
    REVISOR = 'revisor', 'Revisor / Interesado'


class ProyectoMiembro(models.Model):
    """Tabla intermedia proyecto ↔ usuario: quién participa y con qué rol."""

    proyecto = models.ForeignKey(Proyecto, on_delete=models.CASCADE)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    rol_en_proyecto = models.CharField(max_length=10, choices=RolMiembro.choices)
    # Solo para revisores. Vacía = revisor general: revisa todos los requisitos sin lista de verificación
    funcion_revision = models.ForeignKey(
        'catalogos.FuncionRevision', on_delete=models.PROTECT, null=True, blank=True, related_name='miembros')
    # Solo para analistas. El líder gestiona el equipo, organiza el proyecto y genera el SRS (uno por proyecto)
    es_lider = models.BooleanField(default=False)
    # Módulos a cargo del analista; vacío = todos los módulos
    modulos = models.ManyToManyField('Modulo', blank=True, related_name='analistas',
                                     db_table='proyectos_proyecto_miembro_modulo')
    asignado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'proyectos_proyecto_miembro'
        verbose_name = 'miembro del proyecto'
        verbose_name_plural = 'miembros del proyecto'
        constraints = [
            models.UniqueConstraint(fields=['proyecto', 'usuario'], name='proyectos_proyecto_miembro_uk'),
            restriccion_opciones('proyectos_proyecto_miembro', 'rol_en_proyecto', RolMiembro),
            models.CheckConstraint(
                condition=Q(rol_en_proyecto=RolMiembro.REVISOR) | Q(funcion_revision__isnull=True),
                name='proyectos_proyecto_miembro_funcion_solo_revisor'),
            models.CheckConstraint(
                condition=Q(rol_en_proyecto=RolMiembro.ANALISTA) | Q(es_lider=False),
                name='proyectos_proyecto_miembro_lider_solo_analista'),
            models.UniqueConstraint(fields=['proyecto'], condition=Q(es_lider=True),
                                    name='proyectos_proyecto_miembro_un_lider'),
        ]

    def __str__(self):
        return f'{self.usuario} en {self.proyecto.codigo}'

    @property
    def nombre_funcion(self):
        return self.funcion_revision.nombre if self.funcion_revision_id else 'General'

    def descripcion_alcance(self):
        """Texto corto de lo que tiene a cargo un analista."""
        if self.es_lider:
            return 'Líder · todo el proyecto'
        nombres = [m.nombre for m in self.modulos.all()]
        return ', '.join(nombres) if nombres else 'Todos los módulos'


class Modulo(models.Model):
    """Módulo del sistema que se está especificando (p. ej. Agendamiento)."""
    proyecto = models.ForeignKey(Proyecto, on_delete=models.CASCADE, related_name='modulos')
    nombre = models.CharField(max_length=80)

    class Meta:
        db_table = 'proyectos_modulo'
        verbose_name = 'módulo'
        ordering = ['nombre']
        constraints = [
            models.UniqueConstraint(fields=['proyecto', 'nombre'], name='proyectos_modulo_uk'),
        ]

    def __str__(self):
        return self.nombre


class Actor(models.Model):
    """Actor del dominio detectado en los textos (p. ej. Paciente, Médico)."""
    proyecto = models.ForeignKey(Proyecto, on_delete=models.CASCADE, related_name='actores')
    nombre = models.CharField(max_length=80)

    class Meta:
        db_table = 'proyectos_actor'
        verbose_name_plural = 'actores'
        ordering = ['nombre']
        constraints = [
            models.UniqueConstraint(fields=['proyecto', 'nombre'], name='proyectos_actor_uk'),
        ]

    def __str__(self):
        return self.nombre


class TerminoGlosario(models.Model):
    proyecto = models.ForeignKey(Proyecto, on_delete=models.CASCADE, related_name='glosario')
    termino = models.CharField(max_length=80)
    definicion = models.TextField()

    class Meta:
        db_table = 'proyectos_termino_glosario'
        verbose_name = 'término del glosario'
        verbose_name_plural = 'términos del glosario'
        ordering = ['termino']
        constraints = [
            models.UniqueConstraint(fields=['proyecto', 'termino'], name='proyectos_termino_glosario_uk'),
        ]

    def __str__(self):
        return self.termino


# --- Transacciones ---

class MedioCarga(models.TextChoices):
    TEXTO = 'texto', 'Texto directo'
    ARCHIVO = 'archivo', 'Archivo plano'


class FuenteTexto(models.Model):
    """Texto no estructurado cargado al proyecto (pegado o como archivo plano)."""

    proyecto = models.ForeignKey(Proyecto, on_delete=models.CASCADE, related_name='fuentes')
    # Número del texto dentro de su proyecto (1, 2, 3...). No se reutiliza aunque se borre un texto,
    # para que las referencias de la trazabilidad y del SRS no cambien.
    numero = models.PositiveIntegerField(default=0, editable=False)
    tipo_fuente = models.ForeignKey('catalogos.TipoFuente', on_delete=models.PROTECT, related_name='fuentes')
    medio_carga = models.CharField(max_length=10, choices=MedioCarga.choices)
    nombre_archivo = models.CharField(max_length=150, blank=True)
    archivo = models.FileField(upload_to='fuentes/', blank=True)
    contenido = models.TextField()
    fecha_fuente = models.DateField(null=True, blank=True)
    idioma = models.CharField(max_length=5, default='es')
    tamano_bytes = models.PositiveIntegerField(default=0)
    cargado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='fuentes_cargadas')
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'proyectos_fuente_texto'
        verbose_name = 'fuente de texto'
        verbose_name_plural = 'fuentes de texto'
        ordering = ['-creado_en']
        constraints = [
            restriccion_opciones('proyectos_fuente_texto', 'medio_carga', MedioCarga),
            models.UniqueConstraint(fields=['proyecto', 'numero'], name='proyectos_fuente_texto_numero_uk'),
        ]

    def __str__(self):
        return self.nombre_archivo or f'Texto directo #{self.numero}'

    def save(self, *args, **kwargs):
        if self.numero:
            return super().save(*args, **kwargs)
        with transaction.atomic():
            # El UPDATE bloquea la fila del proyecto: dos cargas simultáneas no toman el mismo número
            Proyecto.objects.filter(pk=self.proyecto_id).update(ultimo_numero_fuente=F('ultimo_numero_fuente') + 1)
            self.numero = Proyecto.objects.values_list('ultimo_numero_fuente', flat=True).get(pk=self.proyecto_id)
            return super().save(*args, **kwargs)


class EjecucionPipeline(models.Model):
    """Una corrida del pipeline sobre una o varias fuentes del proyecto."""
    proyecto = models.ForeignKey(Proyecto, on_delete=models.CASCADE, related_name='ejecuciones')
    modelo_lenguaje = models.ForeignKey(
        'catalogos.ModeloLenguaje', on_delete=models.PROTECT, related_name='ejecuciones')
    fuentes = models.ManyToManyField(
        FuenteTexto, through='EjecucionPipelineFuente', related_name='ejecuciones')
    ejecutado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='ejecuciones_pipeline')
    filtrar_ruido = models.BooleanField(default=True)
    segmentar_oraciones = models.BooleanField(default=True)
    detectar_actores = models.BooleanField(default=True)
    sin_pausas = models.BooleanField(default=False)
    estado = models.CharField(
        max_length=12, choices=EstadoEjecucion.choices, default=EstadoEjecucion.PENDIENTE)
    iniciado_en = models.DateTimeField(auto_now_add=True)
    finalizado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'proyectos_ejecucion_pipeline'
        verbose_name = 'ejecución del pipeline'
        verbose_name_plural = 'ejecuciones del pipeline'
        ordering = ['-iniciado_en']
        constraints = [
            restriccion_opciones('proyectos_ejecucion_pipeline', 'estado', EstadoEjecucion),
        ]

    def __str__(self):
        return f'Ejecución #{self.pk} de {self.proyecto.codigo}'


class EjecucionPipelineFuente(models.Model):
    """Tabla intermedia ejecución ↔ fuente de texto."""
    ejecucion_pipeline = models.ForeignKey(EjecucionPipeline, on_delete=models.CASCADE)
    fuente_texto = models.ForeignKey(FuenteTexto, on_delete=models.CASCADE)

    class Meta:
        db_table = 'proyectos_ejecucion_pipeline_fuente'
        verbose_name = 'fuente de la ejecución'
        verbose_name_plural = 'fuentes de la ejecución'
        constraints = [
            models.UniqueConstraint(
                fields=['ejecucion_pipeline', 'fuente_texto'],
                name='proyectos_ejecucion_pipeline_fuente_uk'),
        ]


class EjecucionFase(models.Model):
    """Resultado de una fase dentro de una ejecución del pipeline."""
    ejecucion_pipeline = models.ForeignKey(EjecucionPipeline, on_delete=models.CASCADE, related_name='fases')
    fase_pipeline = models.ForeignKey('catalogos.FasePipeline', on_delete=models.PROTECT, related_name='ejecuciones')
    estado = models.CharField(
        max_length=12, choices=EstadoEjecucion.choices, default=EstadoEjecucion.PENDIENTE)
    duracion_ms = models.PositiveIntegerField(null=True, blank=True)
    resumen_resultado = models.CharField(max_length=255, blank=True)
    iniciado_en = models.DateTimeField(null=True, blank=True)
    finalizado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'proyectos_ejecucion_fase'
        verbose_name = 'fase ejecutada'
        verbose_name_plural = 'fases ejecutadas'
        ordering = ['ejecucion_pipeline', 'fase_pipeline']
        constraints = [
            models.UniqueConstraint(
                fields=['ejecucion_pipeline', 'fase_pipeline'], name='proyectos_ejecucion_fase_uk'),
            restriccion_opciones('proyectos_ejecucion_fase', 'estado', EstadoEjecucion),
        ]

    def __str__(self):
        return f'{self.fase_pipeline} ({self.get_estado_display()})'
