from django import forms
from django.contrib.auth import get_user_model
from django.db import transaction

from apps.cuentas.roles import ANALISTA, REVISOR

from .models import Cliente, Proyecto, ProyectoMiembro, RolMiembro


def usuarios_con_rol(rol):
    return get_user_model().objects.filter(is_active=True, groups__name=rol).order_by('first_name', 'username')


class UsuarioChoiceField(forms.ModelChoiceField):
    """Muestra 'Nombre Apellido' en lugar del nombre de usuario."""
    def label_from_instance(self, usuario):
        return usuario.get_full_name() or usuario.username


class ProyectoForm(forms.ModelForm):
    """
    Crear o editar un proyecto. El cliente se escribe como texto: si no existe
    se crea. Al crear se eligen el analista y el revisor iniciales.
    """
    cliente_nombre = forms.CharField(label='Cliente / organización', max_length=120)
    analista = UsuarioChoiceField(label='Analista', queryset=usuarios_con_rol(ANALISTA))
    revisor = UsuarioChoiceField(label='Revisor', queryset=usuarios_con_rol(REVISOR), required=False,
                                 empty_label='Sin asignar')

    class Meta:
        model = Proyecto
        fields = ['nombre', 'descripcion']
        labels = {'nombre': 'Nombre del proyecto', 'descripcion': 'Descripción'}
        widgets = {
            'nombre': forms.TextInput(attrs={'placeholder': 'Ej. Sistema de citas médicas'}),
            'descripcion': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Los querysets se vuelven a evaluar en cada petición (usuarios nuevos aparecen sin reiniciar)
        self.fields['analista'].queryset = usuarios_con_rol(ANALISTA)
        self.fields['revisor'].queryset = usuarios_con_rol(REVISOR)
        if self.instance.pk:
            # Al editar, el equipo se gestiona aparte (tarjeta "Equipo")
            del self.fields['analista'], self.fields['revisor']
            self.fields['cliente_nombre'].initial = self.instance.cliente.nombre
        for campo in self.fields.values():
            campo.widget.attrs.setdefault('class', 'form-select' if isinstance(campo.widget, forms.Select) else 'form-control')

    @staticmethod
    def siguiente_codigo():
        """PRY-001, PRY-002, ... según el mayor número existente."""
        numeros = [int(c.split('-')[1]) for c in Proyecto.objects.values_list('codigo', flat=True)
                   if c.startswith('PRY-') and c.split('-')[1].isdigit()]
        return f'PRY-{max(numeros, default=0) + 1:03d}'

    @transaction.atomic
    def save(self, creado_por=None):
        proyecto = super().save(commit=False)
        nombre_cliente = self.cleaned_data['cliente_nombre'].strip()
        # iexact evita duplicar "Clínica San Rafael" y "clínica san rafael"
        proyecto.cliente = (Cliente.objects.filter(nombre__iexact=nombre_cliente).first()
                            or Cliente.objects.create(nombre=nombre_cliente))
        es_nuevo = proyecto.pk is None
        if es_nuevo:
            proyecto.codigo = self.siguiente_codigo()
            proyecto.creado_por = creado_por
        proyecto.save()
        if es_nuevo:
            ProyectoMiembro.objects.create(
                proyecto=proyecto, usuario=self.cleaned_data['analista'], rol_en_proyecto=RolMiembro.ANALISTA)
            if self.cleaned_data.get('revisor'):
                ProyectoMiembro.objects.create(
                    proyecto=proyecto, usuario=self.cleaned_data['revisor'], rol_en_proyecto=RolMiembro.REVISOR)
        return proyecto


class MiembroForm(forms.Form):
    """Agregar un usuario al equipo del proyecto. El rol en el proyecto sale de su rol en la plataforma."""
    usuario = UsuarioChoiceField(label='Usuario', queryset=get_user_model().objects.none())

    def __init__(self, *args, proyecto, **kwargs):
        super().__init__(*args, **kwargs)
        self.proyecto = proyecto
        ya_miembros = proyecto.miembros.values_list('pk', flat=True)
        self.fields['usuario'].queryset = (
            get_user_model().objects.filter(is_active=True, groups__name__in=[ANALISTA, REVISOR])
            .exclude(pk__in=ya_miembros).order_by('first_name', 'username'))
        self.fields['usuario'].widget.attrs['class'] = 'form-select'

    def save(self):
        usuario = self.cleaned_data['usuario']
        es_analista = usuario.groups.filter(name=ANALISTA).exists()
        return ProyectoMiembro.objects.create(
            proyecto=self.proyecto, usuario=usuario,
            rol_en_proyecto=RolMiembro.ANALISTA if es_analista else RolMiembro.REVISOR)
