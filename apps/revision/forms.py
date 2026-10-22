from django import forms

from .models import CategoriaObservacion


class ObservacionForm(forms.Form):
    categoria = forms.ChoiceField(label='Categoría', choices=CategoriaObservacion.choices)
    texto = forms.CharField(label='Observación', min_length=10, widget=forms.Textarea(attrs={'rows': 3}),
                            error_messages={'min_length': 'Explica la observación (mínimo 10 caracteres).',
                                            'required': 'Escribe la observación.'})
    solicitar_cambio = forms.BooleanField(label='Es un cambio de alcance (no solo de redacción)', required=False)
