from django import forms

from apps.catalogos.models import PatronEars, SubcaracteristicaCalidad
from apps.proyectos.models import Actor, Modulo

from .models import CriterioAceptacion, Requisito


class DecisionEarsForm(forms.Form):
    """Botones de la tarjeta "Normalización EARS"."""
    ACCIONES = [('aceptar', 'Aceptar'), ('editar', 'Guardar edición'),
                ('regenerar', 'Regenerar'), ('rechazar', 'Rechazar')]

    accion = forms.ChoiceField(choices=ACCIONES)
    patron = forms.ModelChoiceField(queryset=PatronEars.objects.filter(activo=True), required=False)
    texto = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 3, 'class': 'form-control'}))

    def clean(self):
        datos = super().clean()
        if datos.get('accion') == 'editar':
            texto = (datos.get('texto') or '').strip()
            if len(texto) < 15:
                self.add_error('texto', 'Escribe el enunciado completo.')
            elif 'deberá' not in texto.lower():
                self.add_error('texto', 'Un requisito EARS debe incluir «deberá» (p. ej. «El sistema deberá…»).')
        return datos


class SubcaracteristicaField(forms.ModelChoiceField):
    def label_from_instance(self, sub):
        return sub.nombre


class AtributosForm(forms.ModelForm):
    """
    Corrección manual de lo que extrajo y clasificó el pipeline. El actor y el
    módulo se escriben como texto: si no existen en el proyecto, se crean.
    Incluye los atributos de ISO/IEC/IEEE 29148 (justificación, riesgo,
    dificultad y dependencias con otros requisitos del mismo proyecto).
    """
    subcaracteristica_calidad = SubcaracteristicaField(
        label='Característica ISO/IEC 25010', required=False,
        queryset=SubcaracteristicaCalidad.objects.select_related('caracteristica_calidad'))
    actor_nombre = forms.CharField(label='Actor', max_length=80, required=False)
    modulo_nombre = forms.CharField(label='Módulo', max_length=80, required=False)

    class Meta:
        model = Requisito
        fields = ['tipo', 'subcaracteristica_calidad', 'accion', 'objeto', 'condicion', 'prioridad',
                  'justificacion', 'riesgo', 'dificultad', 'dependencias']
        labels = {'accion': 'Acción', 'objeto': 'Objeto', 'condicion': 'Condición', 'prioridad': 'Prioridad MoSCoW',
                  'justificacion': 'Justificación', 'dependencias': 'Depende de'}
        widgets = {'justificacion': forms.Textarea(attrs={'rows': 3}),
                   'dependencias': forms.CheckboxSelectMultiple}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        r = self.instance
        self.fields['actor_nombre'].initial = r.actor.nombre if r.actor else ''
        self.fields['modulo_nombre'].initial = r.modulo.nombre if r.modulo else ''
        # Subcaracterísticas agrupadas por característica en el <select>
        grupos = {}
        for sub in self.fields['subcaracteristica_calidad'].queryset:
            grupos.setdefault(sub.caracteristica_calidad.nombre, []).append((sub.pk, sub.nombre))
        self.fields['subcaracteristica_calidad'].choices = [('', '—')] + list(grupos.items())
        for campo in ('prioridad', 'riesgo', 'dificultad'):
            self.fields[campo].choices = [('', 'Sin asignar')] + list(self.fields[campo].choices)[1:]
        # Solo otros requisitos del mismo proyecto (nunca él mismo)
        self.fields['dependencias'].queryset = (Requisito.objects.filter(proyecto_id=r.proyecto_id)
                                                .exclude(pk=r.pk).order_by('codigo'))
        for nombre, campo in self.fields.items():
            if isinstance(campo.widget, forms.CheckboxSelectMultiple):
                continue  # la lista de dependencias se dibuja a mano en la plantilla
            es_select = isinstance(campo.widget, forms.Select)
            campo.widget.attrs['class'] = 'form-select form-select-sm' if es_select else 'form-control form-control-sm'

    @property
    def filas_dependencias(self):
        """Para la plantilla: cada requisito candidato con su casilla marcada o no."""
        if self.is_bound:
            marcados = {str(v) for v in self.data.getlist('dependencias')}
        else:
            inicial = self.initial.get('dependencias')
            if inicial is None:
                inicial = self.instance.dependencias.all() if self.instance.pk else []
            marcados = {str(getattr(v, 'pk', v)) for v in inicial}
        return [{'requisito': d, 'marcado': str(d.pk) in marcados} for d in self.fields['dependencias'].queryset]

    def save(self, commit=True):
        requisito = super().save(commit=False)
        proyecto = requisito.proyecto
        actor = self.cleaned_data['actor_nombre'].strip()
        modulo = self.cleaned_data['modulo_nombre'].strip()
        requisito.actor = Actor.objects.get_or_create(proyecto=proyecto, nombre=actor.capitalize())[0] if actor else None
        requisito.modulo = Modulo.objects.get_or_create(proyecto=proyecto, nombre=modulo)[0] if modulo else None
        if commit:
            requisito.save()
            self.save_m2m()  # dependencias
        return requisito


class CriterioForm(forms.ModelForm):
    """Criterio de aceptación Given-When-Then."""

    class Meta:
        model = CriterioAceptacion
        fields = ['dado', 'cuando', 'entonces']
        labels = {'dado': 'Dado', 'cuando': 'Cuando', 'entonces': 'Entonces'}
        widgets = {campo: forms.Textarea(attrs={'rows': 2, 'class': 'form-control form-control-sm'})
                   for campo in ('dado', 'cuando', 'entonces')}
