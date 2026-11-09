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
    CaracteristicaCalidad, FasePipeline, ModeloLenguaje, PatronEars, PlantillaSrs, ReglaLexica, SeccionSrs,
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


class TipoFuenteForm(FormularioCatalogo):
    class Meta:
        model = TipoFuente
        fields = ['nombre', 'activo']


PROVEEDORES = [('Anthropic', 'Anthropic (Claude)'), ('Local', 'Local (simulado por reglas)'),
               ('OpenAI', 'OpenAI (aún no integrado)')]


class ModeloLenguajeForm(FormularioCatalogo):
    proveedor = forms.ChoiceField(choices=PROVEEDORES)
    # La clave nunca se devuelve al navegador: vacío = conservar la que ya está guardada
    clave = forms.CharField(
        label='Clave de la API', required=False, strip=True,
        widget=forms.PasswordInput(render_value=False, attrs={'autocomplete': 'new-password',
                                                              'placeholder': 'sk-ant-…'}))
    borrar_clave = forms.BooleanField(label='Borrar la clave guardada (usar la del archivo .env)', required=False)

    class Meta:
        model = ModeloLenguaje
        fields = ['nombre', 'proveedor', 'identificador_api', 'clave', 'borrar_clave', 'activo']
        labels = {'identificador_api': 'Identificador del modelo'}
        help_texts = {'identificador_api': 'Claude: p. ej. claude-opus-5-5 · Simulado: simulado'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        guardada = self.instance.pk and self.instance.tiene_clave
        self.fields['clave'].help_text = (
            f'Hay una clave guardada ({self.instance.clave_visible() or "oculta"}). Déjalo vacío para conservarla '
            'o escribe otra para reemplazarla.' if guardada else
            'Se guarda cifrada y no se vuelve a mostrar. Si la dejas vacía se usa ANTHROPIC_API_KEY del archivo .env.')
        if not guardada:
            del self.fields['borrar_clave']

    def clean(self):
        datos = super().clean()
        proveedor, identificador = datos.get('proveedor'), (datos.get('identificador_api') or '').strip()
        if proveedor == 'Local' and identificador != 'simulado':
            self.add_error('identificador_api', 'El modelo local solo admite el identificador «simulado».')
        if proveedor == 'OpenAI' and datos.get('activo'):
            self.add_error('activo', 'OpenAI todavía no está integrado: no se puede activar.')
        if datos.get('clave') and proveedor == 'Local':
            self.add_error('clave', 'El modelo simulado no usa clave de API.')
        if datos.get('clave') and datos.get('borrar_clave'):
            self.add_error('borrar_clave', 'Escribe una clave nueva o bórrala, no las dos cosas.')
        return datos

    def save(self, commit=True):
        modelo = super().save(commit=False)
        if self.cleaned_data.get('clave'):
            modelo.guardar_clave(self.cleaned_data['clave'])
        elif self.cleaned_data.get('borrar_clave'):
            modelo.guardar_clave('')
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
    'tipo-fuente': Catalogo('tipo de fuente', TipoFuente, TipoFuenteForm, 'modelos', campo_activo='activo'),
    'fase': Catalogo('fase del pipeline', FasePipeline, FaseForm, 'srs', crear=False, eliminar=False,
                     aviso='Las 6 fases son fijas: solo se cambia cómo se muestran.'),
    'plantilla-srs': Catalogo('plantilla SRS', PlantillaSrs, PlantillaSrsForm, 'srs', campo_activo='activa'),
    'seccion-srs': Catalogo('sección del SRS', SeccionSrs, SeccionSrsForm, 'srs', crear=False, eliminar=False,
                            aviso='Las 6 secciones son fijas: solo se cambia su título en el documento.'),
    'diapositiva': Catalogo('diapositiva del carrusel', Diapositiva, DiapositivaForm, 'portada',
                            campo_activo='activa'),
    'pregunta': Catalogo('pregunta frecuente', PreguntaFrecuente, PreguntaFrecuenteForm, 'portada',
                         campo_activo='activa'),
}
