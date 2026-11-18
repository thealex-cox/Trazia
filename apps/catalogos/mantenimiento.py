"""
Mantenimiento de los catálogos desde Trazia (sin el Admin de Django).

Cada catálogo se describe una vez en CATALOGOS: su formulario y qué se
permite (crear, eliminar, activar/desactivar). Las vistas de views.py son
genéricas y trabajan con cualquier entrada de este registro.

Eliminar solo funciona si el registro no está en uso: los modelos protegen
sus relaciones (on_delete=PROTECT) y en ese caso se ofrece desactivarlo.
"""

from dataclasses import dataclass

from django import forms

from apps.portada.models import Diapositiva, PreguntaFrecuente

from .models import (
    CaracteristicaCalidad, FasePipeline, FuncionRevision, ModeloLenguaje, PatronEars, PlantillaSrs, ReglaLexica, SeccionSrs,
    SubcaracteristicaCalidad, TipoDefecto, TipoFuente,
)


class FormularioCatalogo(forms.ModelForm):
    """Aplica las clases de Bootstrap a todos los campos."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for campo in self.fields.values():
            if isinstance(campo.widget, forms.CheckboxInput):
                campo.widget.attrs['class'] = 'form-check-input'
            elif isinstance(campo.widget, forms.Select):
                campo.widget.attrs['class'] = 'form-select'
            else:
                campo.widget.attrs['class'] = 'form-control'


class PatronEarsForm(FormularioCatalogo):
    class Meta:
        model = PatronEars
        fields = ['nombre', 'plantilla', 'ejemplo', 'activo']
        help_texts = {'plantilla': 'Usa <sistema>, <respuesta>, <disparador>… para las partes variables.'}


class CaracteristicaForm(FormularioCatalogo):
    class Meta:
        model = CaracteristicaCalidad
        fields = ['nombre']


class SubcaracteristicaForm(FormularioCatalogo):
    class Meta:
        model = SubcaracteristicaCalidad
        fields = ['caracteristica_calidad', 'nombre']
        labels = {'caracteristica_calidad': 'Característica'}


class TipoDefectoForm(FormularioCatalogo):
    class Meta:
        model = TipoDefecto
        fields = ['nombre', 'descripcion']
        widgets = {'descripcion': forms.Textarea(attrs={'rows': 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # La regla de multiplicidad se reconoce por este nombre (apps/nlp/defectos.py)
        if self.instance.pk and self.instance.nombre == 'Multiplicidad':
            self.fields['nombre'].disabled = True
            self.fields['nombre'].help_text = 'Este nombre lo usa la regla de verbos coordinados: no se puede cambiar.'


class ReglaLexicaForm(FormularioCatalogo):
    class Meta:
        model = ReglaLexica
        fields = ['codigo', 'tipo_defecto', 'patron', 'accion_sugerida', 'activa']
        labels = {'patron': 'Términos', 'accion_sugerida': 'Acción sugerida', 'tipo_defecto': 'Tipo de defecto'}
        help_texts = {'patron': 'Separados por coma, p. ej. «rápido, fácil, amigable». Se busca cada término '
                                'como palabra completa (también su plural).',
                      'codigo': 'Por ejemplo RL-07.'}
        widgets = {'patron': forms.Textarea(attrs={'rows': 2})}


class FuncionRevisionForm(FormularioCatalogo):
    class Meta:
        model = FuncionRevision
        fields = ['nombre', 'descripcion', 'alcance', 'caracteristicas', 'lista_verificacion', 'icono',
                  'aprueba_srs', 'orden', 'activa']
        labels = {'caracteristicas': 'Características ISO/IEC 25010', 'lista_verificacion': 'Lista de verificación',
                  'descripcion': 'Descripción'}
        help_texts = {
            'alcance': 'Qué requisitos le toca revisar a esta función.',
            'caracteristicas': 'Solo con alcance «no funcionales»: limita la función a esas características '
                               '(p. ej. Seguridad). Vacío = todos los no funcionales.',
            'lista_verificacion': 'Un punto por línea. El revisor debe confirmarlos todos para aprobar.',
            'icono': 'Nombre de un icono de Bootstrap Icons, p. ej. bi-shield-lock.',
            'aprueba_srs': 'Su revisor firma el «Aprobó» del documento SRS. Debe haber una sola función así.',
        }

    def clean_aprueba_srs(self):
        aprueba = self.cleaned_data['aprueba_srs']
        otras = FuncionRevision.objects.filter(aprueba_srs=True).exclude(pk=self.instance.pk)
        if aprueba and otras.exists():
            self.add_error('aprueba_srs', f'Ya aprueba el SRS la función «{otras.first()}»: desmárcala primero.')
        return aprueba
        widgets = {'descripcion': forms.Textarea(attrs={'rows': 2}),
                   'lista_verificacion': forms.Textarea(attrs={'rows': 5}),
                   'caracteristicas': forms.SelectMultiple(attrs={'size': 6})}


class TipoFuenteForm(FormularioCatalogo):
    class Meta:
        model = TipoFuente
        fields = ['nombre', 'activo']


PROVEEDORES = [('Anthropic', 'Anthropic (Claude)'), ('Local', 'Local (simulado por reglas)'),
               ('OpenAI', 'OpenAI (aún no integrado)')]


class ModeloLenguajeForm(FormularioCatalogo):
    proveedor = forms.ChoiceField(choices=PROVEEDORES)
    # Se guarda cifrada (ModeloLenguaje.guardar_clave). Solo el administrador ve este formulario.
    clave = forms.CharField(
        label='Clave de la API', required=False, strip=True,
        widget=forms.PasswordInput(render_value=True, attrs={'autocomplete': 'off', 'placeholder': 'sk-ant-…',
                                                             'spellcheck': 'false'}),
        help_text='Se guarda cifrada. Si la dejas vacía se usa ANTHROPIC_API_KEY del archivo .env.')

    class Meta:
        model = ModeloLenguaje
        fields = ['nombre', 'proveedor', 'identificador_api', 'clave', 'activo']
        labels = {'identificador_api': 'Identificador del modelo'}
        help_texts = {'identificador_api': 'Claude: p. ej. claude-opus-5-5 · Simulado: simulado'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.initial['clave'] = self.instance.clave()

    def clean(self):
        datos = super().clean()
        proveedor, identificador = datos.get('proveedor'), (datos.get('identificador_api') or '').strip()
        if proveedor == 'Local' and identificador != 'simulado':
            self.add_error('identificador_api', 'El modelo local solo admite el identificador «simulado».')
        if proveedor == 'OpenAI' and datos.get('activo'):
            self.add_error('activo', 'OpenAI todavía no está integrado: no se puede activar.')
        if datos.get('clave') and proveedor == 'Local':
            self.add_error('clave', 'El modelo simulado no usa clave de API.')
        return datos

    def save(self, commit=True):
        modelo = super().save(commit=False)
        modelo.guardar_clave(self.cleaned_data.get('clave', ''))  # vacía = se borra y se usa la del .env
        if commit:
            modelo.save()
        return modelo


class FaseForm(FormularioCatalogo):
    class Meta:
        model = FasePipeline
        fields = ['nombre', 'descripcion', 'icono']
        widgets = {'descripcion': forms.Textarea(attrs={'rows': 3})}
        help_texts = {'icono': 'Nombre de un icono de Bootstrap Icons, p. ej. bi-search.'}


class PlantillaSrsForm(FormularioCatalogo):
    class Meta:
        model = PlantillaSrs
        fields = ['nombre', 'descripcion', 'activa']
        widgets = {'descripcion': forms.Textarea(attrs={'rows': 2})}
        help_texts = {'nombre': 'Si el nombre contiene «Resumida», trae solo introducción y requisitos.'}


class SeccionSrsForm(FormularioCatalogo):
    class Meta:
        model = SeccionSrs
        fields = ['titulo']


class DiapositivaForm(FormularioCatalogo):
    class Meta:
        model = Diapositiva
        fields = ['titulo', 'texto', 'imagen', 'icono', 'boton_texto', 'boton_enlace', 'orden', 'desde', 'hasta',
                  'activa']
        widgets = {'texto': forms.Textarea(attrs={'rows': 2}),
                   'desde': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
                   'hasta': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
                   'imagen': forms.ClearableFileInput(attrs={'accept': '.jpg,.jpeg,.png,.webp'})}
        help_texts = {'boton_enlace': 'Ruta de Trazia (/cuentas/registro/), sección de la portada (#funciones) o https://…'}


class PreguntaFrecuenteForm(FormularioCatalogo):
    class Meta:
        model = PreguntaFrecuente
        fields = ['pregunta', 'respuesta', 'orden', 'activa']
        widgets = {'respuesta': forms.Textarea(attrs={'rows': 4})}


@dataclass
class Catalogo:
    titulo: str                 # en singular, para "Nuevo …" / "Editar …"
    modelo: type
    formulario: type
    pestana: str                # ancla de la pestaña en /catalogos/#…
    crear: bool = True
    eliminar: bool = True
    campo_activo: str = ''      # 'activo' / 'activa' si se puede activar y desactivar
    aviso: str = ''             # advertencia que se muestra al editar


CATALOGOS = {
    'patron': Catalogo('patrón EARS', PatronEars, PatronEarsForm, 'ears', campo_activo='activo',
                       aviso='El generador simulado reconoce los 6 patrones por su nombre: si renombras uno, '
                             'deja de proponerlo (Claude sí usa los nombres nuevos).'),
    'caracteristica': Catalogo('característica de calidad', CaracteristicaCalidad, CaracteristicaForm, 'iso',
                               aviso='El clasificador simulado reconoce los nombres originales de ISO/IEC 25010.'),
    'subcaracteristica': Catalogo('subcaracterística de calidad', SubcaracteristicaCalidad, SubcaracteristicaForm,
                                  'iso', aviso='El clasificador simulado reconoce los nombres originales de ISO/IEC 25010.'),
    'tipo-defecto': Catalogo('tipo de defecto', TipoDefecto, TipoDefectoForm, 'reglas'),
    'regla': Catalogo('regla léxica', ReglaLexica, ReglaLexicaForm, 'reglas', campo_activo='activa'),
    'modelo': Catalogo('modelo de lenguaje', ModeloLenguaje, ModeloLenguajeForm, 'modelos', campo_activo='activo'),
    'funcion-revision': Catalogo('función de revisión', FuncionRevision, FuncionRevisionForm, 'revision',
                                 campo_activo='activa',
                                 aviso='Los cambios en la lista de verificación valen para los dictámenes nuevos; '
                                       'los anteriores guardan la lista que se usó en su momento.'),
    'tipo-fuente': Catalogo('tipo de fuente', TipoFuente, TipoFuenteForm, 'modelos', campo_activo='activo'),
    'fase': Catalogo('fase del pipeline', FasePipeline, FaseForm, 'srs', crear=False, eliminar=False,
                     aviso='Las 6 fases son fijas: solo se cambia cómo se muestran.'),
    'plantilla-srs': Catalogo('plantilla SRS', PlantillaSrs, PlantillaSrsForm, 'srs', campo_activo='activa'),
    'seccion-srs': Catalogo('sección del SRS', SeccionSrs, SeccionSrsForm, 'srs', crear=False, eliminar=False,
                            aviso='Las 5 secciones son las de ISO/IEC/IEEE 29148 (cláusula 9.6): solo se cambia su título '
                                  'en el documento.'),
    'diapositiva': Catalogo('diapositiva del carrusel', Diapositiva, DiapositivaForm, 'portada',
                            campo_activo='activa'),
    'pregunta': Catalogo('pregunta frecuente', PreguntaFrecuente, PreguntaFrecuenteForm, 'portada',
                         campo_activo='activa'),
}
