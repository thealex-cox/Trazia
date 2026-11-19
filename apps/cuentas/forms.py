import re
from io import BytesIO

from PIL import Image, ImageOps
from django import forms
from django.contrib.auth import get_user_model, password_validation
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import Group
from django.core.files.base import ContentFile
from django.core.validators import FileExtensionValidator
from django.db import transaction

from .models import LADO_FOTO, MAX_FOTO, perfil_de
from .roles import ADMINISTRADOR, ANALISTA, REVISOR, ROLES, rol_de

Usuario = get_user_model()


class LoginForm(AuthenticationForm):
    username = forms.CharField(
        label='Usuario o correo electrónico',
        widget=forms.TextInput(attrs={'autofocus': True, 'placeholder': 'usuario o nombre@dominio.ec', 'autocomplete': 'username'}),
    )
    password = forms.CharField(
        label='Contraseña',
        strip=False,
        widget=forms.PasswordInput(attrs={'placeholder': '••••••••', 'autocomplete': 'current-password'}),
    )
    recordar = forms.BooleanField(label='Mantener sesión iniciada', required=False, initial=True)

    error_messages = {
        'invalid_login': 'Usuario o contraseña incorrectos. Verifica tus datos e inténtalo de nuevo.',
        'inactive': 'Esta cuenta está desactivada. Contacta al administrador.',
    }

    solicitud = None  # si la cuenta espera aprobación, la vista muestra su estado en vez del error

    def clean(self):
        from apps.core.actividad import ip_de

        from . import bloqueo
        texto = (self.cleaned_data.get('username') or '').strip()
        ip = ip_de(self.request) if self.request else None
        minutos = bloqueo.minutos_bloqueado(texto, ip)
        if minutos:  # no se comprueba la contraseña mientras dure el bloqueo
            raise forms.ValidationError(
                f'Demasiados intentos fallidos. Por seguridad, espera {minutos} minuto{"s" if minutos > 1 else ""} '
                'antes de volver a intentarlo, o restablece tu contraseña.', code='bloqueado')
        try:
            datos = super().clean()
        except forms.ValidationError:
            self.solicitud = self._solicitud_en_espera()
            if self.solicitud:
                raise forms.ValidationError('Tu cuenta todavía no está activa.', code='solicitud')
            if bloqueo.registrar_fallo(texto, ip):
                raise forms.ValidationError(
                    'Demasiados intentos fallidos. Bloqueamos el ingreso a esta cuenta durante unos minutos '
                    'y avisamos a su dueño por correo.', code='bloqueado')
            restantes = bloqueo.intentos_restantes(texto)
            if restantes <= 2:
                raise forms.ValidationError(
                    f'{self.error_messages["invalid_login"]} Te queda{"n" if restantes > 1 else ""} {restantes} '
                    f'intento{"s" if restantes > 1 else ""} antes de que el ingreso se bloquee unos minutos.',
                    code='invalid_login')
            raise
        bloqueo.limpiar(self.get_user())
        return datos

    def _solicitud_en_espera(self):
        """
        Solicitud pendiente o rechazada de esta cuenta, solo si la contraseña es correcta: así nadie puede
        averiguar, probando correos, quién pidió una cuenta.
        """
        from .models import EstadoSolicitud
        usuario_o_correo = (self.cleaned_data.get('username') or '').strip()
        clave = self.cleaned_data.get('password') or ''
        if not usuario_o_correo or not clave:
            return None
        campo = 'email__iexact' if '@' in usuario_o_correo else 'username__iexact'
        usuario = Usuario.objects.filter(**{campo: usuario_o_correo}, is_active=False).first()
        if usuario is None or not usuario.check_password(clave):
            return None
        solicitud = getattr(usuario, 'solicitud', None)
        return solicitud if solicitud and solicitud.estado != EstadoSolicitud.APROBADA else None


class RegistroForm(forms.Form):
    """Registro público: crea la cuenta inactiva y una solicitud para el administrador."""
    first_name = forms.CharField(label='Nombres', max_length=150)
    last_name = forms.CharField(label='Apellidos', max_length=150)
    email = forms.EmailField(label='Correo electrónico', help_text='Con este correo iniciarás sesión.')
    organizacion = forms.CharField(label='Organización o institución', max_length=120)
    rol_solicitado = forms.ChoiceField(label='¿Cómo usarás Trazia?', widget=forms.RadioSelect)
    mensaje = forms.CharField(label='Mensaje para el administrador (opcional)', required=False, max_length=500,
                              widget=forms.Textarea(attrs={'rows': 2, 'placeholder': 'Por ejemplo: en qué proyecto trabajarás'}))
    password1 = forms.CharField(label='Contraseña', strip=False,
                                widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}),
                                help_text='Al menos 8 caracteres; no puede ser solo números.')
    password2 = forms.CharField(label='Confirmar contraseña', strip=False,
                                widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}))

    def __init__(self, *args, **kwargs):
        from .models import RolSolicitado
        super().__init__(*args, **kwargs)
        self.fields['rol_solicitado'].choices = RolSolicitado.choices
        _clases(self)
        self.fields['rol_solicitado'].widget.attrs['class'] = 'form-check-input'

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if Usuario.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('Ya hay una cuenta o una solicitud con este correo. Inicia sesión para ver su estado.')
        return email

    def clean(self):
        datos = super().clean()
        p1, p2 = datos.get('password1'), datos.get('password2')
        if p1 and p2 and p1 != p2:
            self.add_error('password2', 'Las contraseñas no coinciden.')
        elif p1:
            provisional = Usuario(username=(datos.get('email') or '').split('@')[0], email=datos.get('email') or '',
                                  first_name=datos.get('first_name') or '', last_name=datos.get('last_name') or '')
            try:
                password_validation.validate_password(p1, provisional)
            except forms.ValidationError as error:
                self.add_error('password1', error)
        return datos

    @transaction.atomic
    def save(self):
        from .models import SolicitudCuenta
        datos = self.cleaned_data
        usuario = Usuario(username=_usuario_libre(datos['email']), email=datos['email'], is_active=False,
                          first_name=datos['first_name'].strip(), last_name=datos['last_name'].strip())
        usuario.set_password(datos['password1'])
        usuario.save()
        return SolicitudCuenta.objects.create(usuario=usuario, organizacion=datos['organizacion'].strip(),
                                              rol_solicitado=datos['rol_solicitado'],
                                              mensaje=datos['mensaje'].strip())


def _usuario_libre(email):
    """Nombre de usuario a partir del correo (cmendez@x.ec -> cmendez, cmendez2…)."""
    import re
    base = re.sub(r'[^\w.@+-]', '', email.split('@')[0].lower())[:140] or 'usuario'
    nombre, n = base, 1
    while Usuario.objects.filter(username__iexact=nombre).exists():
        n += 1
        nombre = f'{base}{n}'
    return nombre


# --- Gestión de usuarios (Administrador) y perfil ---

def _clases(form):
    for campo in form.fields.values():
        if isinstance(campo.widget, (forms.CheckboxInput, forms.CheckboxSelectMultiple)):
            campo.widget.attrs.setdefault('class', 'form-check-input')
        elif isinstance(campo.widget, forms.Select):
            campo.widget.attrs.setdefault('class', 'form-select')
        else:
            campo.widget.attrs.setdefault('class', 'form-control')


def administradores_activos():
    """Usuarios activos con rol Administrador (por grupo, o superusuario sin grupo)."""
    return [u for u in Usuario.objects.filter(is_active=True).prefetch_related('groups')
            if rol_de(u) == ADMINISTRADOR]


def proyectos_donde_es_unico_analista(usuario):
    from apps.proyectos.models import ProyectoMiembro, RolMiembro  # import local: evita ciclo entre apps
    propios = ProyectoMiembro.objects.filter(usuario=usuario, rol_en_proyecto=RolMiembro.ANALISTA)
    return [m.proyecto for m in propios.select_related('proyecto')
            if not ProyectoMiembro.objects.filter(proyecto=m.proyecto, rol_en_proyecto=RolMiembro.ANALISTA)
            .exclude(usuario=usuario).exists()]


class UsuarioForm(forms.ModelForm):
    """
    Crear o editar una cuenta. El rol es un grupo de Django: al guardar se
    reemplaza el grupo del usuario. Al crear, la contraseña es obligatoria;
    al editar, se deja vacía para no cambiarla.
    """
    rol = forms.ChoiceField(label='Rol', choices=[(r, r) for r in ROLES])
    password1 = forms.CharField(label='Contraseña', required=False, strip=False,
                                widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}))
    password2 = forms.CharField(label='Confirmar contraseña', required=False, strip=False,
                                widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}))

    class Meta:
        model = Usuario
        fields = ['username', 'first_name', 'last_name', 'email', 'is_active']
        labels = {'username': 'Nombre de usuario', 'first_name': 'Nombres', 'last_name': 'Apellidos',
                  'email': 'Correo electrónico', 'is_active': 'Cuenta activa'}
        help_texts = {'username': 'Sin espacios. Sirve para iniciar sesión (también vale el correo).'}

    def __init__(self, *args, actor=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.actor = actor
        self.es_nuevo = self.instance.pk is None
        self.fields['email'].required = True
        self.fields['first_name'].required = True
        if self.es_nuevo:
            self.fields['password1'].required = self.fields['password2'].required = True
            self.fields['is_active'].initial = True
        else:
            self.fields['rol'].initial = rol_de(self.instance)
            self.fields['password1'].label = 'Nueva contraseña'
            self.fields['password1'].help_text = 'Déjala vacía para no cambiarla.'
        _clases(self)

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if Usuario.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError('Ya existe una cuenta con ese correo.')
        return email

    def clean(self):
        datos = super().clean()
        p1, p2 = datos.get('password1'), datos.get('password2')
        if p1 or p2:
            if p1 != p2:
                self.add_error('password2', 'Las contraseñas no coinciden.')
            else:
                try:
                    password_validation.validate_password(p1, self.instance)
                except forms.ValidationError as error:
                    self.add_error('password1', error)

        rol, activo = datos.get('rol'), datos.get('is_active')
        if not self.es_nuevo and rol:
            rol_actual = rol_de(self.instance)
            if self.actor and self.instance.pk == self.actor.pk:
                if not activo:
                    raise forms.ValidationError('No puedes desactivar tu propia cuenta.')
                if rol != rol_actual:
                    raise forms.ValidationError('No puedes cambiar tu propio rol.')
            # Nunca dejar el sistema sin administradores activos
            if rol_actual == ADMINISTRADOR and (rol != ADMINISTRADOR or not activo):
                if not [u for u in administradores_activos() if u.pk != self.instance.pk]:
                    raise forms.ValidationError(
                        'Es el único administrador activo: el sistema se quedaría sin administrador.')
            # Un proyecto no puede quedarse sin analista
            if rol_actual == ANALISTA and (rol != ANALISTA or not activo):
                proyectos = proyectos_donde_es_unico_analista(self.instance)
                if proyectos:
                    codigos = ', '.join(p.codigo for p in proyectos)
                    raise forms.ValidationError(
                        f'Es el único analista de {codigos}. Asigna otro analista a esos proyectos primero.')
        return datos

    @transaction.atomic
    def save(self, commit=True):
        usuario = super().save(commit=False)
        if self.cleaned_data.get('password1'):
            usuario.set_password(self.cleaned_data['password1'])
        rol = self.cleaned_data['rol']
        usuario.is_staff = rol == ADMINISTRADOR
        usuario.save()
        usuario.groups.set([Group.objects.get_or_create(name=rol)[0]])
        # El rol dentro de cada proyecto sigue al rol de la plataforma
        if rol in (ANALISTA, REVISOR):
            from apps.proyectos.models import RolMiembro
            usuario.proyectomiembro_set.update(
                rol_en_proyecto=RolMiembro.ANALISTA if rol == ANALISTA else RolMiembro.REVISOR)
        return usuario


class AsignarProyectosForm(forms.Form):
    """Proyectos en los que participa un analista o un revisor."""
    proyectos = forms.ModelMultipleChoiceField(label='Proyectos', required=False, queryset=None,
                                               widget=forms.CheckboxSelectMultiple)

    def __init__(self, *args, usuario, **kwargs):
        from apps.proyectos.models import Proyecto
        super().__init__(*args, **kwargs)
        self.usuario = usuario
        campo = self.fields['proyectos']
        campo.queryset = Proyecto.objects.select_related('cliente').order_by('codigo')
        campo.label_from_instance = lambda p: f'{p.codigo} · {p.nombre} ({p.cliente})'
        campo.initial = list(usuario.proyectos.values_list('pk', flat=True))

    def clean_proyectos(self):
        elegidos = set(self.cleaned_data['proyectos'])
        quitados = [p for p in proyectos_donde_es_unico_analista(self.usuario) if p not in elegidos]
        if quitados:
            raise forms.ValidationError(
                'No puedes quitarlo de ' + ', '.join(p.codigo for p in quitados) + ': es su único analista.')
        return elegidos

    @transaction.atomic
    def save(self, actor):
        from apps.core.actividad import registrar
        from apps.proyectos.models import ProyectoMiembro, RolMiembro
        rol = RolMiembro.ANALISTA if rol_de(self.usuario) == ANALISTA else RolMiembro.REVISOR
        nombre = self.usuario.get_full_name() or self.usuario.username
        actuales = {m.proyecto: m for m in
                    ProyectoMiembro.objects.filter(usuario=self.usuario).select_related('proyecto')}
        elegidos = self.cleaned_data['proyectos']
        for proyecto in elegidos - set(actuales):
            ProyectoMiembro.objects.create(proyecto=proyecto, usuario=self.usuario, rol_en_proyecto=rol)
            registrar(actor, proyecto, 'asignar_miembro', f'Agregó a {nombre} como {RolMiembro(rol).label}')
        for proyecto in set(actuales) - elegidos:
            actuales[proyecto].delete()
            registrar(actor, proyecto, 'quitar_miembro', f'Quitó a {nombre} del equipo')
        return elegidos


class PerfilForm(forms.ModelForm):
    """Datos personales que cada usuario puede cambiar de sí mismo (los del User y los de su Perfil)."""
    cargo = forms.CharField(label='Cargo', max_length=80, required=False,
                            help_text='Opcional. Se muestra junto a tu nombre, p. ej. "Analista funcional".')
    telefono = forms.CharField(label='Teléfono', max_length=20, required=False,
                               widget=forms.TextInput(attrs={'inputmode': 'tel', 'autocomplete': 'tel'}))
    recibir_avisos = forms.BooleanField(
        label='Recibir avisos por correo', required=False,
        help_text='Requisitos que esperan tu revisión, observaciones y aprobaciones. '
                  'Los correos de tu cuenta (contraseña, solicitud) llegan siempre.')

    class Meta:
        model = Usuario
        fields = ['first_name', 'last_name', 'email']
        labels = {'first_name': 'Nombres', 'last_name': 'Apellidos', 'email': 'Correo electrónico'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.perfil = perfil_de(self.instance)
        self.fields['cargo'].initial = self.perfil.cargo
        self.fields['telefono'].initial = self.perfil.telefono
        self.fields['recibir_avisos'].initial = self.perfil.recibir_avisos
        self.fields['first_name'].required = self.fields['email'].required = True
        _clases(self)

    def clean_telefono(self):
        telefono = ' '.join(self.cleaned_data['telefono'].split())
        if telefono and not re.fullmatch(r'\+?[\d\s()-]{7,20}', telefono):
            raise forms.ValidationError('Usa solo números, espacios, guiones o paréntesis (p. ej. +593 99 123 4567).')
        return telefono

    def save(self, commit=True):
        usuario = super().save(commit)
        self.perfil.cargo = self.cleaned_data['cargo'].strip()
        self.perfil.telefono = self.cleaned_data['telefono']
        self.perfil.recibir_avisos = self.cleaned_data['recibir_avisos']
        if commit:
            self.perfil.save()
        return usuario

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if Usuario.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError('Ya existe una cuenta con ese correo.')
        return email


class FotoPerfilForm(forms.Form):
    """
    Sube la foto de perfil. La imagen se valida con Pillow (no basta la extensión), se endereza según
    su EXIF, se recorta cuadrada al centro y se guarda como WebP de LADO_FOTO px: pesa poco y no
    conserva los metadatos del archivo original (p. ej. la ubicación GPS de una foto del celular).
    """
    foto = forms.ImageField(
        label='Foto de perfil',
        validators=[FileExtensionValidator(['jpg', 'jpeg', 'png', 'webp'])],
        widget=forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': 'image/jpeg,image/png,image/webp'}),
        help_text='JPG, PNG o WebP de hasta 3 MB. Se recorta cuadrada al centro.')

    def clean_foto(self):
        foto = self.cleaned_data['foto']
        if foto.size > MAX_FOTO:
            raise forms.ValidationError('La imagen no puede pesar más de 3 MB.')
        try:
            foto.seek(0)
            imagen = ImageOps.exif_transpose(Image.open(foto))
            imagen = ImageOps.fit(imagen.convert('RGB'), (LADO_FOTO, LADO_FOTO), Image.Resampling.LANCZOS)
        except (OSError, ValueError, Image.DecompressionBombError):
            raise forms.ValidationError('No se pudo leer la imagen. Prueba con otro archivo JPG, PNG o WebP.')
        salida = BytesIO()
        imagen.save(salida, 'WEBP', quality=85)
        return ContentFile(salida.getvalue(), name='foto.webp')

    def save(self, usuario):
        perfil = perfil_de(usuario)
        if perfil.foto:
            perfil.foto.delete(save=False)  # el nombre es fijo por usuario: se reemplaza el archivo
        perfil.foto.save('foto.webp', self.cleaned_data['foto'], save=True)
        return perfil
