"""
Configuración del proyecto: Plataforma web para la transformación de lenguaje
natural en especificaciones de requisitos de software (ISO/IEC/IEEE 29148:2018).
"""

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / '.env')

SECRET_KEY = os.getenv('SECRET_KEY', 'django-insecure-cambiar-en-produccion')
DEBUG = os.getenv('DEBUG', 'True') == 'True'
ALLOWED_HOSTS = os.getenv('ALLOWED_HOSTS', 'localhost,127.0.0.1').split(',')
CSRF_TRUSTED_ORIGINS = [o for o in os.getenv('CSRF_TRUSTED_ORIGINS', '').split(',') if o]


INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    # Módulos de la plataforma
    'apps.core',
    'apps.cuentas',
    'apps.proyectos',
    'apps.requisitos',
    'apps.revision',
    'apps.documentos',
    'apps.catalogos',
    'apps.asistente',
    'apps.portada',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.auth.middleware.LoginRequiredMiddleware',
    'apps.cuentas.sesion.MiddlewareInactividad',
    'apps.core.actividad.MiddlewareAuditoria',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'apps.core.context_processors.plataforma',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'


# Base de datos PostgreSQL (credenciales en .env)
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': os.getenv('DB_NAME', 'tesis_db'),
        'USER': os.getenv('DB_USER', 'postgres'),
        'PASSWORD': os.getenv('DB_PASSWORD', ''),
        'HOST': os.getenv('DB_HOST', 'localhost'),
        'PORT': os.getenv('DB_PORT', '5432'),
    }
}


AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]


LANGUAGE_CODE = 'es-ec'
TIME_ZONE = 'America/Guayaquil'
USE_I18N = True
USE_TZ = True


STATIC_URL = 'static/'
STATICFILES_DIRS = [BASE_DIR / 'static']

# Archivos subidos (textos de origen) y generados (exportaciones del SRS)
MEDIA_URL = 'media/'
MEDIA_ROOT = BASE_DIR / 'media'

# Textos pegados de hasta ~5 MB (el valor por defecto de Django es 2.5 MB)
DATA_UPLOAD_MAX_MEMORY_SIZE = 6 * 1024 * 1024

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'


# Autenticación: todas las vistas requieren sesión salvo las marcadas con @login_not_required
AUTHENTICATION_BACKENDS = ['apps.cuentas.backends.UsuarioOCorreoBackend']
LOGIN_URL = 'cuentas:login'
LOGIN_REDIRECT_URL = 'core:dashboard'
LOGOUT_REDIRECT_URL = 'core:dashboard'  # sin sesión, la raíz muestra la página de inicio pública
PASSWORD_RESET_TIMEOUT = 60 * 60 * 24  # el enlace para restablecer la contraseña vale 24 horas

# Seguridad del inicio de sesión (apps/cuentas/bloqueo.py y apps/cuentas/sesion.py)
BLOQUEO_INTENTOS_CUENTA = int(os.getenv('BLOQUEO_INTENTOS_CUENTA', '5'))   # fallos seguidos sobre una cuenta
BLOQUEO_INTENTOS_IP = int(os.getenv('BLOQUEO_INTENTOS_IP', '20'))          # fallos desde una misma IP
BLOQUEO_VENTANA_MIN = int(os.getenv('BLOQUEO_VENTANA_MIN', '15'))          # ventana y duración del bloqueo
SESION_INACTIVIDAD_MIN = int(os.getenv('SESION_INACTIVIDAD_MIN', '30'))    # sin «Mantener sesión iniciada»
SESION_INACTIVIDAD_RECORDAR_HORAS = int(os.getenv('SESION_INACTIVIDAD_RECORDAR_HORAS', '8'))
SESSION_COOKIE_AGE = 60 * 60 * 24 * 14  # tope absoluto de una sesión recordada: 2 semanas
SESSION_COOKIE_HTTPONLY = True


# Correo: recuperar la contraseña y avisos del flujo (apps/core/correo.py).
# Sin EMAIL_HOST los correos se escriben en la consola del servidor (útil para desarrollo y la demo).
EMAIL_HOST = os.getenv('EMAIL_HOST', '')
EMAIL_PORT = int(os.getenv('EMAIL_PORT', '587'))
EMAIL_HOST_USER = os.getenv('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.getenv('EMAIL_HOST_PASSWORD', '')
EMAIL_USE_TLS = os.getenv('EMAIL_USE_TLS', 'True') == 'True'
EMAIL_TIMEOUT = 10
EMAIL_BACKEND = os.getenv('EMAIL_BACKEND', 'django.core.mail.backends.smtp.EmailBackend' if EMAIL_HOST
                          else 'django.core.mail.backends.console.EmailBackend')
DEFAULT_FROM_EMAIL = os.getenv('DEFAULT_FROM_EMAIL', 'Trazia <no-responder@trazia.local>')
# Dirección pública del sitio, para los enlaces de los avisos que no salen de una petición
SITIO_URL = os.getenv('SITIO_URL', 'http://localhost:8000').rstrip('/')
