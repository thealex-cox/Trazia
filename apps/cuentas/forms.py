from django import forms
from django.contrib.auth.forms import AuthenticationForm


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
