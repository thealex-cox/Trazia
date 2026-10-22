from django import forms
from django.contrib.auth import get_user_model, password_validation
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import Group
from django.db import transaction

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
    """Datos personales que cada usuario puede cambiar de sí mismo."""

    class Meta:
        model = Usuario
        fields = ['first_name', 'last_name', 'email']
        labels = {'first_name': 'Nombres', 'last_name': 'Apellidos', 'email': 'Correo electrónico'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['first_name'].required = self.fields['email'].required = True
        _clases(self)

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if Usuario.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError('Ya existe una cuenta con ese correo.')
        return email
