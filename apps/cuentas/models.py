"""
Solicitudes de cuenta (registro con aprobación).

Quien se registra desde la página de inicio queda con una cuenta inactiva y una SolicitudCuenta pendiente.
El administrador la aprueba (eligiendo el rol: la cuenta se activa) o la rechaza con un motivo.
Mientras tanto, la persona ve el estado de su solicitud (cuentas/solicitud_estado.html), también si intenta
iniciar sesión, en lugar de un error genérico.
"""

from django.conf import settings
from django.db import models


class EstadoSolicitud(models.TextChoices):
    PENDIENTE = 'pendiente', 'En revisión'
    APROBADA = 'aprobada', 'Aprobada'
    RECHAZADA = 'rechazada', 'Rechazada'


class RolSolicitado(models.TextChoices):
    # Valores iguales a los nombres de los grupos (apps/cuentas/roles.py); nadie puede pedir ser administrador
    ANALISTA = 'Analista de requisitos', 'Analista de requisitos (redacto y valido requisitos)'
    REVISOR = 'Revisor / Interesado', 'Revisor / Interesado (reviso y apruebo)'


class SolicitudCuenta(models.Model):
    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='solicitud')
    organizacion = models.CharField('Organización o institución', max_length=120)
    rol_solicitado = models.CharField('¿Cómo usarás Trazia?', max_length=30, choices=RolSolicitado.choices)
    mensaje = models.TextField('Mensaje para el administrador', blank=True, max_length=500)
    estado = models.CharField(max_length=10, choices=EstadoSolicitud.choices, default=EstadoSolicitud.PENDIENTE)
    motivo_rechazo = models.CharField(max_length=255, blank=True)
    creada_en = models.DateTimeField(auto_now_add=True)
    resuelta_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name='solicitudes_resueltas')
    resuelta_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'cuentas_solicitud'
        verbose_name = 'solicitud de cuenta'
        verbose_name_plural = 'solicitudes de cuenta'
        ordering = ['-creada_en']

    def __str__(self):
        return f'{self.usuario} · {self.get_estado_display()}'


# --- Perfil (datos que el User de Django no trae) ---

MAX_FOTO = 3 * 1024 * 1024  # 3 MB antes de procesarla
LADO_FOTO = 320  # px: la foto se recorta cuadrada y se guarda a este tamaño


def _ruta_foto(perfil, nombre):
    return f'perfiles/usuario_{perfil.usuario_id}.webp'


class Perfil(models.Model):
    """
    Foto, cargo y teléfono de cada usuario. Se crea al primer uso (`perfil_de`).
    La foto no es pública: se entrega por cuentas:foto a usuarios con sesión.
    """
    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='perfil')
    foto = models.ImageField('Foto de perfil', upload_to=_ruta_foto, blank=True)
    cargo = models.CharField('Cargo', max_length=80, blank=True,
                             help_text='Opcional. Se muestra junto a tu nombre, p. ej. "Analista funcional".')
    telefono = models.CharField('Teléfono', max_length=20, blank=True)
    recibir_avisos = models.BooleanField(
        'Recibir avisos por correo', default=True,
        help_text='Requisitos que esperan tu revisión, observaciones y aprobaciones. '
                  'Los correos de tu cuenta (contraseña, solicitud) llegan siempre.')
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'cuentas_perfil'
        verbose_name = 'perfil'
        verbose_name_plural = 'perfiles'

    def __str__(self):
        return f'Perfil de {self.usuario}'

    @property
    def foto_url(self):
        """URL de la foto con marca de versión (el navegador no se queda con la anterior); '' si no tiene."""
        if not self.foto:
            return ''
        from django.urls import reverse
        return f"{reverse('cuentas:foto', args=[self.usuario_id])}?v={int(self.actualizado_en.timestamp())}"

    def quitar_foto(self):
        if self.foto:
            self.foto.delete(save=False)
        self.foto = ''
        self.save()


def perfil_de(usuario):
    """Perfil del usuario (lo crea vacío si aún no existe)."""
    try:
        return usuario.perfil
    except Perfil.DoesNotExist:
        return Perfil.objects.get_or_create(usuario=usuario)[0]


def foto_url_de(usuario):
    """URL de la foto sin crear perfiles de paso ('' si no hay)."""
    try:
        return usuario.perfil.foto_url
    except (Perfil.DoesNotExist, AttributeError):
        return ''


class IntentoIngreso(models.Model):
    """
    Intento fallido de inicio de sesión, para bloquear temporalmente los ataques de fuerza bruta
    (apps/cuentas/bloqueo.py). `cuenta` identifica la cuenta atacada: 'u:<id>' si existe
    (así cuentan juntos los intentos por usuario y por correo) o el texto escrito si no.
    Se borran solos al entrar bien y los de más de un día.
    """
    cuenta = models.CharField(max_length=160, db_index=True)
    ip = models.GenericIPAddressField(null=True, blank=True, db_index=True)
    creado_en = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = 'cuentas_intento_ingreso'
        verbose_name = 'intento de ingreso fallido'
        verbose_name_plural = 'intentos de ingreso fallidos'

    def __str__(self):
        return f'{self.cuenta} desde {self.ip} · {self.creado_en:%d/%m %H:%M}'
