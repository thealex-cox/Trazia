from pathlib import Path

from django import forms
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

from apps.catalogos.models import FuncionRevision, TipoFuente
from apps.cuentas.roles import ANALISTA, REVISOR

from . import texto as utilidades_texto
from .models import Cliente, FuenteTexto, MedioCarga, Modulo, Proyecto, ProyectoMiembro, RolMiembro


def usuarios_con_rol(rol):
    return get_user_model().objects.filter(is_active=True, groups__name=rol).order_by('first_name', 'username')


class UsuarioChoiceField(forms.ModelChoiceField):
    """Muestra 'Nombre Apellido' en lugar del nombre de usuario."""
    def label_from_instance(self, usuario):
        return usuario.get_full_name() or usuario.username


class UsuariosMultipleChoiceField(forms.ModelMultipleChoiceField):
    """Varios usuarios, mostrados como 'Nombre Apellido'."""
    def label_from_instance(self, usuario):
        return usuario.get_full_name() or usuario.username


class ProyectoForm(forms.ModelForm):
    """
    Crear o editar un proyecto. El cliente se escribe como texto: si no existe
    se crea. Al crear se elige el equipo inicial: el analista líder, otros
    analistas y los revisores, cada uno con su función (campo funcion_<id>).
    """
    PREFIJO_FUNCION = 'funcion_'

    cliente_nombre = forms.CharField(label='Cliente / organización', max_length=120)
    analista = UsuarioChoiceField(label='Analista líder', queryset=usuarios_con_rol(ANALISTA))
    analistas = UsuariosMultipleChoiceField(
        label='Otros analistas', queryset=usuarios_con_rol(ANALISTA), required=False,
        help_text='Opcional. Los módulos de cada uno se asignan después en la tarjeta «Equipo».')
    revisores = UsuariosMultipleChoiceField(
        label='Revisores', queryset=usuarios_con_rol(REVISOR), required=False,
        help_text='Opcional. Elige la función de cada revisor; «General» revisa todos los requisitos.')

    class Meta:
        model = Proyecto
        fields = ['nombre', 'descripcion', 'fecha_inicio', 'fecha_fin_estimada']
        labels = {'nombre': 'Nombre del proyecto', 'descripcion': 'Descripción',
                  'fecha_inicio': 'Fecha de inicio', 'fecha_fin_estimada': 'Fecha fin estimada'}
        help_texts = {'fecha_fin_estimada': 'Opcional. Si pasa sin cerrarse el proyecto, se marca como atrasado.'}
        widgets = {
            'nombre': forms.TextInput(attrs={'placeholder': 'Ej. Sistema de citas médicas'}),
            'descripcion': forms.Textarea(attrs={'rows': 3}),
            'fecha_inicio': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
            'fecha_fin_estimada': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
        }

    def clean(self):
        datos = super().clean()
        inicio, fin = datos.get('fecha_inicio'), datos.get('fecha_fin_estimada')
        if inicio and fin and fin < inicio:
            self.add_error('fecha_fin_estimada', 'La fecha fin estimada no puede ser anterior a la fecha de inicio.')
        if 'revisores' in self.fields:
            self.funciones_revisores = self._funciones_de(datos.get('revisores') or [])
        return datos

    def _funciones_de(self, revisores):
        """Función elegida para cada revisor marcado ({usuario_id: FuncionRevision o None = general})."""
        activas = {str(f.pk): f for f in self.funciones}
        funciones = {}
        for revisor in revisores:
            valor = self.data.get(f'{self.PREFIJO_FUNCION}{revisor.pk}', '')
            if valor and valor not in activas:
                self.add_error('revisores', f'La función elegida para {revisor.get_full_name() or revisor.username} '
                                            'no existe o está inactiva.')
            funciones[revisor.pk] = activas.get(valor)
        return funciones

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Los querysets se vuelven a evaluar en cada petición (usuarios nuevos aparecen sin reiniciar)
        self.fields['analista'].queryset = usuarios_con_rol(ANALISTA)
        self.fields['analistas'].queryset = usuarios_con_rol(ANALISTA)
        self.fields['revisores'].queryset = usuarios_con_rol(REVISOR)
        self.funciones = list(FuncionRevision.objects.filter(activa=True))
        if self.instance.pk:
            # Al editar, el equipo se gestiona aparte (tarjeta "Equipo")
            del self.fields['analista'], self.fields['analistas'], self.fields['revisores']
            self.fields['cliente_nombre'].initial = self.instance.cliente.nombre
        for campo in self.fields.values():
            if isinstance(campo, forms.ModelMultipleChoiceField):
                continue  # las listas con casillas se dibujan a mano en la plantilla
            campo.widget.attrs.setdefault('class', 'form-select' if isinstance(campo.widget, forms.Select) else 'form-control')

    def _marcados(self, campo):
        valores = self.data.getlist(campo) if self.is_bound and hasattr(self.data, 'getlist') else []
        return {str(v) for v in valores}

    @property
    def filas_analistas(self):
        """Para la plantilla: cada analista con su casilla (marcada si se envió con errores)."""
        marcados = self._marcados('analistas')
        return [{'usuario': u, 'marcado': str(u.pk) in marcados} for u in self.fields['analistas'].queryset]

    @property
    def filas_revisores(self):
        """Para la plantilla: cada revisor con su casilla y la función elegida."""
        marcados = self._marcados('revisores')
        return [{'usuario': u, 'marcado': str(u.pk) in marcados,
                 'funcion': self.data.get(f'{self.PREFIJO_FUNCION}{u.pk}', '') if self.is_bound else ''}
                for u in self.fields['revisores'].queryset]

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
            lider = self.cleaned_data['analista']
            ProyectoMiembro.objects.create(  # el analista elegido como líder
                proyecto=proyecto, usuario=lider, rol_en_proyecto=RolMiembro.ANALISTA, es_lider=True)
            for analista in self.cleaned_data.get('analistas') or []:
                if analista.pk != lider.pk:  # si también se marcó al líder en la lista, no se duplica
                    ProyectoMiembro.objects.create(
                        proyecto=proyecto, usuario=analista, rol_en_proyecto=RolMiembro.ANALISTA)
            for revisor in self.cleaned_data.get('revisores') or []:
                ProyectoMiembro.objects.create(
                    proyecto=proyecto, usuario=revisor, rol_en_proyecto=RolMiembro.REVISOR,
                    funcion_revision=self.funciones_revisores.get(revisor.pk))
        return proyecto


class MiembroForm(forms.Form):
    """
    Agregar un usuario al equipo del proyecto en dos pasos: primero se elige
    qué se agrega (analista o revisor) y luego la persona y lo propio del rol:
    módulos para el analista, función para el revisor.
    """
    rol = forms.ChoiceField(label='¿Qué vas a agregar?', choices=RolMiembro.choices, required=False)
    usuario = UsuarioChoiceField(label='Usuario', queryset=get_user_model().objects.none())
    funcion_revision = forms.ModelChoiceField(
        label='Función (solo revisores)', queryset=FuncionRevision.objects.none(), required=False,
        empty_label='General (revisa todo)',
        help_text='Cada función revisa los requisitos de su alcance con su propia lista de verificación.')
    modulos = forms.ModelMultipleChoiceField(
        label='Módulos a su cargo (solo analistas)', queryset=Modulo.objects.none(), required=False,
        widget=forms.CheckboxSelectMultiple,
        help_text='Sin marcar ninguno, el analista trabaja en todos los módulos.')

    def __init__(self, *args, proyecto, **kwargs):
        super().__init__(*args, **kwargs)
        self.proyecto = proyecto
        ya_miembros = proyecto.miembros.values_list('pk', flat=True)
        self.fields['usuario'].queryset = (
            get_user_model().objects.filter(is_active=True, groups__name__in=[ANALISTA, REVISOR])
            .exclude(pk__in=ya_miembros).order_by('first_name', 'username'))
        self.fields['usuario'].widget.attrs['class'] = 'form-select'
        self.fields['funcion_revision'].queryset = FuncionRevision.objects.filter(activa=True)
        self.fields['funcion_revision'].widget.attrs['class'] = 'form-select'
        self.fields['modulos'].queryset = proyecto.modulos.all()

    # Personas que se pueden agregar, separadas por rol (cada paso de la ventana muestra las suyas)
    @property
    def analistas_disponibles(self):
        return self.fields['usuario'].queryset.filter(groups__name=ANALISTA)

    @property
    def revisores_disponibles(self):
        return self.fields['usuario'].queryset.filter(groups__name=REVISOR)

    def clean(self):
        datos = super().clean()
        usuario = datos.get('usuario')
        es_analista_en_plataforma = bool(usuario) and usuario.groups.filter(name=ANALISTA).exists()
        rol = datos.get('rol') or (RolMiembro.ANALISTA if es_analista_en_plataforma else RolMiembro.REVISOR)
        if usuario and (rol == RolMiembro.ANALISTA) != es_analista_en_plataforma:
            nombre = usuario.get_full_name() or usuario.username
            self.add_error('usuario', f'{nombre} no tiene el rol de {RolMiembro(rol).label.lower()} en la plataforma.')
        self.es_analista = rol == RolMiembro.ANALISTA
        if self.es_analista and datos.get('funcion_revision'):
            self.add_error('funcion_revision', 'La función de revisión solo se asigna a revisores.')
        if usuario and not self.es_analista and datos.get('modulos'):
            self.add_error('modulos', 'Los módulos solo se asignan a analistas.')
        return datos

    def save(self):
        miembro = ProyectoMiembro.objects.create(
            proyecto=self.proyecto, usuario=self.cleaned_data['usuario'],
            rol_en_proyecto=RolMiembro.ANALISTA if self.es_analista else RolMiembro.REVISOR,
            funcion_revision=None if self.es_analista else self.cleaned_data.get('funcion_revision'))
        if self.es_analista:
            miembro.modulos.set(self.cleaned_data.get('modulos') or [])
        return miembro


class ModulosAnalistaForm(forms.Form):
    """Cambiar los módulos a cargo de un analista del proyecto."""
    modulos = forms.ModelMultipleChoiceField(
        label='Módulos a su cargo', queryset=Modulo.objects.none(), required=False,
        widget=forms.CheckboxSelectMultiple,
        help_text='Sin marcar ninguno, el analista trabaja en todos los módulos.')

    def __init__(self, *args, miembro, **kwargs):
        super().__init__(*args, **kwargs)
        self.miembro = miembro
        self.fields['modulos'].queryset = miembro.proyecto.modulos.all()
        if not self.is_bound:
            self.initial['modulos'] = list(miembro.modulos.values_list('pk', flat=True))

    def save(self):
        self.miembro.modulos.set(self.cleaned_data.get('modulos') or [])
        return self.miembro


# --- Ingesta de texto (Parte 3) ---

EXTENSIONES_PERMITIDAS = ('.txt', '.md')
TAMANO_MAXIMO = 5 * 1024 * 1024  # 5 MB por archivo


class VariosArchivosInput(forms.ClearableFileInput):
    """Permite seleccionar varios archivos en un mismo campo."""
    allow_multiple_selected = True


class VariosArchivosField(forms.FileField):
    widget = VariosArchivosInput

    def clean(self, data, initial=None):
        if not data:
            return []
        lista = data if isinstance(data, (list, tuple)) else [data]
        return [super(VariosArchivosField, self).clean(a, initial) for a in lista]


class IngestaForm(forms.Form):
    """
    Carga de texto no estructurado. La pestaña elegida llega en `medio_carga`:
      - 'texto':   se usa el campo `contenido`.
      - 'archivo': se usan los archivos de `archivos` (cada uno será una fuente).
    """
    medio_carga = forms.ChoiceField(choices=MedioCarga.choices, widget=forms.HiddenInput,
                                    initial=MedioCarga.TEXTO)
    tipo_fuente = forms.ModelChoiceField(label='Tipo de fuente', queryset=TipoFuente.objects.none(),
                                         empty_label=None)
    fecha_fuente = forms.DateField(label='Fecha de la fuente', required=False,
                                   widget=forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'))
    contenido = forms.CharField(label='Contenido', required=False, strip=False,
                                widget=forms.Textarea(attrs={'rows': 11, 'placeholder':
                                    'Pega aquí la minuta, la transcripción o tus notas...'}))
    archivos = VariosArchivosField(label='Archivos', required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['tipo_fuente'].queryset = TipoFuente.objects.filter(activo=True)
        self.fields['tipo_fuente'].widget.attrs['class'] = 'form-select'
        # El calendario no permite elegir fechas posteriores a hoy.
        self.fields['fecha_fuente'].widget.attrs.update({
            'class': 'form-control', 'max': timezone.localdate().isoformat()})
        self.fields['contenido'].widget.attrs['class'] = 'form-control'
        self.fields['archivos'].widget.attrs.update({'accept': ','.join(EXTENSIONES_PERMITIDAS), 'class': 'd-none'})

    def clean_fecha_fuente(self):
        fecha = self.cleaned_data.get('fecha_fuente')
        if fecha and fecha > timezone.localdate():
            raise forms.ValidationError('La fecha de la fuente no puede ser posterior a hoy.')
        return fecha

    def _validar_texto(self, contenido, nombre='El texto'):
        """Devuelve (texto limpio, idioma) o lanza ValidationError."""
        limpio = utilidades_texto.limpiar(contenido)
        if len(limpio) < utilidades_texto.MIN_CARACTERES:
            raise forms.ValidationError(
                f'{nombre} está vacío o es demasiado corto (mínimo {utilidades_texto.MIN_CARACTERES} caracteres).')
        idioma = utilidades_texto.detectar_idioma(limpio)
        if idioma and idioma != 'es':
            raise forms.ValidationError(f'{nombre} no parece estar en español. La plataforma solo procesa textos en español.')
        return limpio, idioma or 'es'

    def clean(self):
        datos = super().clean()
        medio = datos.get('medio_carga')
        self.fuentes = []  # lista de dicts listos para crear FuenteTexto
        if medio == MedioCarga.TEXTO:
            try:
                limpio, idioma = self._validar_texto(datos.get('contenido') or '')
            except forms.ValidationError as error:
                self.add_error('contenido', error)
                return datos
            self.fuentes.append({'contenido': limpio, 'idioma': idioma, 'nombre_archivo': '', 'archivo': None})
        elif medio == MedioCarga.ARCHIVO:
            archivos = datos.get('archivos') or []
            if not archivos:
                self.add_error('archivos', 'Selecciona al menos un archivo.')
            for archivo in archivos:
                if Path(archivo.name).suffix.lower() not in EXTENSIONES_PERMITIDAS:
                    self.add_error('archivos', f'{archivo.name}: formato no admitido (solo .txt o .md).')
                    continue
                if archivo.size > TAMANO_MAXIMO:
                    self.add_error('archivos', f'{archivo.name}: supera el máximo de 5 MB.')
                    continue
                bruto = archivo.read()
                try:
                    limpio, idioma = self._validar_texto(utilidades_texto.decodificar(bruto), archivo.name)
                except forms.ValidationError as error:
                    self.add_error('archivos', error)
                    continue
                self.fuentes.append({'contenido': limpio, 'idioma': idioma,
                                     'nombre_archivo': archivo.name[:150], 'archivo': (archivo.name, bruto)})
        return datos

    @transaction.atomic
    def save(self, proyecto, usuario):
        creadas = []
        for datos in self.fuentes:
            fuente = FuenteTexto(
                proyecto=proyecto, cargado_por=usuario,
                tipo_fuente=self.cleaned_data['tipo_fuente'],
                fecha_fuente=self.cleaned_data.get('fecha_fuente'),
                medio_carga=self.cleaned_data['medio_carga'],
                nombre_archivo=datos['nombre_archivo'],
                contenido=datos['contenido'], idioma=datos['idioma'],
                tamano_bytes=len(datos['contenido'].encode('utf-8')),
            )
            if datos['archivo']:
                nombre, bruto = datos['archivo']
                fuente.archivo.save(nombre, ContentFile(bruto), save=False)  # copia original en media/fuentes/
            fuente.save()
            creadas.append(fuente)
        return creadas


# --- Ejecución del pipeline (Parte 4) ---

class FuentesField(forms.ModelMultipleChoiceField):
    def label_from_instance(self, fuente):
        return f'{fuente} · {fuente.tipo_fuente}'


class EjecucionForm(forms.Form):
    """Qué textos procesar, con qué modelo y con qué opciones de preprocesamiento."""
    fuentes = FuentesField(label='Textos a procesar', queryset=FuenteTexto.objects.none(),
                           widget=forms.CheckboxSelectMultiple,
                           error_messages={'required': 'Selecciona al menos un texto.'})
    modelo_lenguaje = forms.ModelChoiceField(label='Modelo de lenguaje', queryset=None, empty_label=None)
    filtrar_ruido = forms.BooleanField(label='Filtrar ruido conversacional', required=False, initial=True)
    segmentar_oraciones = forms.BooleanField(label='Segmentar por oraciones (si no, por párrafos)',
                                             required=False, initial=True)
    detectar_actores = forms.BooleanField(label='Detectar actores del dominio', required=False, initial=True)

    def __init__(self, *args, proyecto, **kwargs):
        from apps.catalogos.models import ModeloLenguaje
        super().__init__(*args, **kwargs)
        # Solo los textos que aún no pasaron por el pipeline
        pendientes = proyecto.fuentes.filter(ejecuciones__isnull=True).select_related('tipo_fuente')
        self.fields['fuentes'].queryset = pendientes
        self.fields['fuentes'].initial = list(pendientes.values_list('pk', flat=True))
        from apps.nlp import claude, proveedores
        modelos = ModeloLenguaje.objects.filter(activo=True)
        campo = self.fields['modelo_lenguaje']
        campo.queryset = modelos
        campo.label_from_instance = lambda m: (
            f'{m} — falta la clave de la API' if proveedores.es_claude(m) and not claude.disponible(m.clave())
            else str(m))
        # Claude por defecto cuando hay clave; si no, el simulado
        preferido = next((m for m in modelos if proveedores.es_claude(m) and claude.disponible(m.clave())), None)
        campo.initial = (preferido or modelos.filter(identificador_api=proveedores.SIMULADO).first()
                         or modelos.first())
        campo.widget.attrs['class'] = 'form-select form-select-sm'
