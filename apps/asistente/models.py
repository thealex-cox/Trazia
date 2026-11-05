"""
Datos del asistente virtual (el chat de la esquina).

- ConfiguracionAsistente: una sola fila con el prompt, el modelo y los límites (pantalla del administrador).
- Conversacion / Mensaje: el historial de cada usuario (solo el texto que se ve en pantalla).
- NotaMemoria: lo que el asistente aprendió de cada usuario; se agrega al prompt en las conversaciones nuevas.
"""

from django.conf import settings
from django.db import models


class Esfuerzo(models.TextChoices):
    BAJO = 'low', 'Bajo (respuestas rápidas)'
    MEDIO = 'medium', 'Medio'
    ALTO = 'high', 'Alto (más análisis, más lento)'


class ConfiguracionAsistente(models.Model):
    """Configuración única del asistente. Se obtiene siempre con ConfiguracionAsistente.actual()."""
    prompt_sistema = models.TextField(
        'Prompt del sistema',
        help_text='Instrucciones de cómo debe comportarse el asistente. Los datos del usuario, su memoria y las '
                  'consultas a los proyectos se agregan solos.')
    modelo = models.ForeignKey(
        'catalogos.ModeloLenguaje', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
        verbose_name='Modelo de lenguaje', help_text='Vacío o simulado: responde con las preguntas frecuentes, sin IA.')
    esfuerzo = models.CharField('Esfuerzo de razonamiento', max_length=6, choices=Esfuerzo.choices,
                                default=Esfuerzo.BAJO)
    max_tokens = models.PositiveIntegerField('Largo máximo de cada respuesta (tokens)', default=4000)
    leer_proyectos = models.BooleanField(
        'Consultar los datos de los proyectos', default=True,
        help_text='Solo lectura y solo de los proyectos que cada usuario puede ver.')
    memoria_activa = models.BooleanField('Aprender de cada usuario (memoria)', default=True)
    max_conversaciones = models.PositiveSmallIntegerField(
        'Conversaciones guardadas por usuario', default=20, help_text='Al pasar el límite se borra la más antigua.')
    max_mensajes_contexto = models.PositiveSmallIntegerField(
        'Mensajes anteriores que se envían a Claude', default=20,
        help_text='Más mensajes dan más contexto, pero cada respuesta es más lenta y costosa.')
    max_notas_memoria = models.PositiveSmallIntegerField('Notas de memoria por usuario', default=15)
    actualizado_en = models.DateTimeField(auto_now=True)
    actualizado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                        related_name='+')

    class Meta:
        db_table = 'asistente_configuracion'
        verbose_name = 'configuración del asistente'
        verbose_name_plural = 'configuración del asistente'

    def __str__(self):
        return 'Configuración del asistente'

    @classmethod
    def actual(cls):
        from .prompts import PROMPT_POR_DEFECTO
        configuracion = cls.objects.select_related('modelo').first()
        if configuracion is None:
            from apps.catalogos.models import ModeloLenguaje
            modelo = ModeloLenguaje.objects.filter(proveedor__iexact='anthropic', activo=True).first()
            configuracion = cls.objects.create(prompt_sistema=PROMPT_POR_DEFECTO, modelo=modelo)
        return configuracion


class Conversacion(models.Model):
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name='conversaciones_asistente')
    titulo = models.CharField(max_length=80)
    creada_en = models.DateTimeField(auto_now_add=True)
    actualizada_en = models.DateTimeField(auto_now=True)
    # Cuántos mensajes del usuario ya se revisaron para la memoria (para no procesarlos dos veces)
    revisados_memoria = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = 'asistente_conversacion'
        verbose_name = 'conversación'
        verbose_name_plural = 'conversaciones'
        ordering = ['-actualizada_en']

    def __str__(self):
        return self.titulo


class RolMensaje(models.TextChoices):
    USUARIO = 'user', 'Usuario'
    ASISTENTE = 'assistant', 'Asistente'


class Mensaje(models.Model):
    conversacion = models.ForeignKey(Conversacion, on_delete=models.CASCADE, related_name='mensajes')
    rol = models.CharField(max_length=10, choices=RolMensaje.choices)
    texto = models.TextField()
    # Consultas que hizo el asistente para responder (p. ej. ["buscar_requisitos"]); se muestran bajo la respuesta
    consultas = models.JSONField(default=list, blank=True)
    con_ia = models.BooleanField(default=True, help_text='Falso si respondió con las preguntas frecuentes.')
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'asistente_mensaje'
        verbose_name = 'mensaje'
        verbose_name_plural = 'mensajes'
        ordering = ['creado_en', 'pk']

    def __str__(self):
        return f'{self.get_rol_display()}: {self.texto[:40]}'


class NotaMemoria(models.Model):
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name='memoria_asistente')
    texto = models.CharField(max_length=200)
    creada_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'asistente_nota_memoria'
        verbose_name = 'nota de memoria'
        verbose_name_plural = 'notas de memoria'
        ordering = ['creada_en', 'pk']

    def __str__(self):
        return self.texto
