from django import forms

from apps.catalogos.models import ModeloLenguaje

from .models import ConfiguracionAsistente

LIMITES = {
    'max_tokens': (500, 32000),
    'max_conversaciones': (1, 100),
    'max_mensajes_contexto': (2, 100),
    'max_notas_memoria': (0, 50),
}


class ConfiguracionForm(forms.ModelForm):
    class Meta:
        model = ConfiguracionAsistente
        fields = ['prompt_sistema', 'modelo', 'esfuerzo', 'max_tokens', 'leer_proyectos', 'memoria_activa',
                  'max_conversaciones', 'max_mensajes_contexto', 'max_notas_memoria']
        widgets = {'prompt_sistema': forms.Textarea(attrs={'rows': 16, 'class': 'form-control font-monospace small'})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['modelo'].queryset = ModeloLenguaje.objects.filter(activo=True)
        self.fields['modelo'].empty_label = 'Sin IA (solo preguntas frecuentes)'
        for nombre, campo in self.fields.items():
            if isinstance(campo.widget, forms.CheckboxInput):
                campo.widget.attrs['class'] = 'form-check-input'
            elif isinstance(campo.widget, forms.Select):
                campo.widget.attrs['class'] = 'form-select'
            elif nombre != 'prompt_sistema':
                campo.widget.attrs['class'] = 'form-control'
            if nombre in LIMITES:
                campo.min_value, campo.max_value = LIMITES[nombre]
                campo.widget.attrs.update(min=LIMITES[nombre][0], max=LIMITES[nombre][1])

    def clean(self):
        datos = super().clean()
        for nombre, (minimo, maximo) in LIMITES.items():
            valor = datos.get(nombre)
            if valor is not None and not minimo <= valor <= maximo:
                self.add_error(nombre, f'Debe estar entre {minimo} y {maximo}.')
        if not (datos.get('prompt_sistema') or '').strip():
            self.add_error('prompt_sistema', 'El prompt no puede quedar vacío.')
        return datos
