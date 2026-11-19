"""
Configuración del proyecto: Plataforma web para la transformación de lenguaje
natural en especificaciones de requisitos de software (ISO/IEC/IEEE 29148:2018).
"""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / '.env')


def _lista(nombre, defecto=''):
    return [v.strip() for v in os.getenv(nombre, defecto).split(',') if v.strip()]


# Seguro por defecto: sin DEBUG=True en el .env, Trazia arranca en modo producción
DEBUG = os.getenv('DEBUG', 'False') == 'True'
CLAVE_INSEGURA = 'django-insecure-cambiar-en-produccion'
SECRET_KEY = os.getenv('SECRET_KEY', CLAVE_INSEGURA)
ALLOWED_HOSTS = _lista('ALLOWED_HOSTS', 'localhost,127.0.0.1')
CSRF_TRUSTED_ORIGINS = _lista('CSRF_TRUSTED_ORIGINS')

if not DEBUG and (SECRET_KEY == CLAVE_INSEGURA or len(SECRET_KEY) < 50):
    raise ImproperlyConfigured(
        'En producción (DEBUG=False) define en el .env una SECRET_KEY propia de 50 caracteres o más. Genérala con:\n'
        '  python -c "from django.core.management.utils import get_random_secret_key as g; print(g())"')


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
    # (en producción se agrega WhiteNoise aquí; ver «Producción» al final)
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
        'CONN_MAX_AGE': int(os.getenv('DB_CONN_MAX_AGE', '60')),  # reutiliza conexiones entre peticiones
        'CONN_HEALTH_CHECKS': True,
        'OPTIONS': {'sslmode': os.getenv('DB_SSLMODE')} if os.getenv('DB_SSLMODE') else {},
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
STATIC_ROOT = BASE_DIR / 'staticfiles'  # destino de «collectstatic» (producción)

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


# --- Registro de errores (consola: lo recogen Docker, systemd o el proveedor de hosting) ---
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {'simple': {'format': '{asctime} {levelname} {name}: {message}', 'style': '{'}},
    'handlers': {'consola': {'class': 'logging.StreamHandler', 'formatter': 'simple'}},
    'root': {'handlers': ['consola'], 'level': os.getenv('LOG_LEVEL', 'INFO')},
    'loggers': {'django.request': {'handlers': ['consola'], 'level': 'ERROR', 'propagate': False}},
}


# --- Producción (DEBUG=False) ---
if not DEBUG:
    # Archivos estáticos servidos por la propia aplicación, comprimidos y con nombre versionado
    MIDDLEWARE.insert(MIDDLEWARE.index('django.middleware.security.SecurityMiddleware') + 1,
                      'whitenoise.middleware.WhiteNoiseMiddleware')
    STORAGES = {
        'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
        'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage'},
    }

    # HTTPS: déjalo en True salvo que la demo se sirva sin certificado (p. ej. por IP en una red local)
    HTTPS = os.getenv('HTTPS', 'True') == 'True'
    SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = HTTPS
    SECURE_SSL_REDIRECT = HTTPS and os.getenv('SECURE_SSL_REDIRECT', 'True') == 'True'
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')  # detrás de Nginx, Render, Railway...
    SECURE_HSTS_SECONDS = int(os.getenv('SECURE_HSTS_SECONDS', '2592000')) if HTTPS else 0  # 30 días
    SECURE_HSTS_INCLUDE_SUBDOMAINS = os.getenv('SECURE_HSTS_INCLUDE_SUBDOMAINS', 'False') == 'True'
    SECURE_REFERRER_POLICY = 'same-origin'
    X_FRAME_OPTIONS = 'DENY'
    # /salud/ responde también por HTTP: los chequeos del balanceador no siempre usan HTTPS
    SECURE_REDIRECT_EXEMPT = [r'^salud/$']
    # HSTS para subdominios y la lista «preload» de los navegadores son difíciles de revertir y dependen del
    # dominio: se activan a mano (SECURE_HSTS_INCLUDE_SUBDOMAINS) solo si todo el dominio usa HTTPS.
    SILENCED_SYSTEM_CHECKS = ['security.W005', 'security.W021']
