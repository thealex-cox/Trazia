"""
Contenido editable de la página de inicio pública (la que se ve antes de iniciar sesión).

El administrador mantiene las diapositivas del carrusel y las preguntas frecuentes desde Catálogos base,
pestaña "Página de inicio" (apps/catalogos/mantenimiento.py).
"""

from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

MAX_IMAGEN = 3 * 1024 * 1024  # 3 MB


def validar_peso(archivo):
    if archivo.size > MAX_IMAGEN:
        raise ValidationError('La imagen no puede pesar más de 3 MB.')


def validar_enlace(valor):
    # Página de Trazia (/…), ancla de la portada (#…) o una dirección web completa
    if valor and not (valor.startswith(('/', '#', 'https://', 'http://')) and not valor.startswith('//')):
        raise ValidationError('Usa una ruta de Trazia (p. ej. /cuentas/registro/), un ancla (#funciones) o una dirección https://…')


class Diapositiva(models.Model):
    titulo = models.CharField('Título', max_length=90)
    texto = models.CharField('Texto', max_length=240)
    imagen = models.ImageField(
        'Imagen', upload_to='portada/', blank=True,
        validators=[FileExtensionValidator(['jpg', 'jpeg', 'png', 'webp']), validar_peso],
        help_text='Opcional. JPG, PNG o WebP de hasta 3 MB, idealmente horizontal (1600×900). Sin imagen se muestra el icono.')
    icono = models.CharField('Icono', max_length=40, default='bi-stars',
                             help_text='Se usa si no hay imagen. Nombre de Bootstrap Icons, p. ej. bi-magic.')
    boton_texto = models.CharField('Texto del botón', max_length=40, blank=True)
    boton_enlace = models.CharField('Enlace del botón', max_length=200, blank=True, validators=[validar_enlace])
    orden = models.PositiveSmallIntegerField('Orden', default=0, help_text='Las de número menor salen primero.')
    activa = models.BooleanField('Activa', default=True)
    desde = models.DateField('Mostrar desde', null=True, blank=True, help_text='Opcional, para avisos temporales.')
    hasta = models.DateField('Mostrar hasta', null=True, blank=True)

    class Meta:
        db_table = 'portada_diapositiva'
        verbose_name = 'diapositiva'
        verbose_name_plural = 'diapositivas'
        ordering = ['orden', 'pk']

    def __str__(self):
        return self.titulo

    def clean(self):
        if self.desde and self.hasta and self.hasta < self.desde:
            raise ValidationError({'hasta': 'Debe ser posterior a «Mostrar desde».'})
        if bool(self.boton_texto) != bool(self.boton_enlace):
            raise ValidationError('El botón necesita texto y enlace (o deja los dos vacíos).')

    @classmethod
    def visibles(cls):
        hoy = timezone.localdate()
        return cls.objects.filter(activa=True).filter(
            Q(desde__isnull=True) | Q(desde__lte=hoy), Q(hasta__isnull=True) | Q(hasta__gte=hoy))

    @property
    def vigente(self):
        hoy = timezone.localdate()
        return self.activa and (not self.desde or self.desde <= hoy) and (not self.hasta or self.hasta >= hoy)


class PreguntaFrecuente(models.Model):
    pregunta = models.CharField('Pregunta', max_length=160)
    respuesta = models.TextField('Respuesta', max_length=800)
    orden = models.PositiveSmallIntegerField('Orden', default=0)
    activa = models.BooleanField('Activa', default=True)

    class Meta:
        db_table = 'portada_pregunta'
        verbose_name = 'pregunta frecuente'
        verbose_name_plural = 'preguntas frecuentes'
        ordering = ['orden', 'pk']

    def __str__(self):
        return self.pregunta
