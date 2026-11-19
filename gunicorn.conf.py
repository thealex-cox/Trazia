"""
Configuración de Gunicorn (servidor de Trazia en producción; no funciona en Windows: allí usa Docker).

    gunicorn -c gunicorn.conf.py config.wsgi
"""
import os

bind = f"0.0.0.0:{os.getenv('PORT', '8000')}"     # Render, Railway y similares definen PORT
workers = int(os.getenv('WEB_CONCURRENCY', '3'))  # regla habitual: 2 × núcleos + 1
threads = int(os.getenv('GUNICORN_THREADS', '2'))
timeout = int(os.getenv('GUNICORN_TIMEOUT', '180'))  # el pipeline con Claude puede tardar
graceful_timeout = 30
accesslog = '-'
errorlog = '-'
forwarded_allow_ips = '*'  # confía en el X-Forwarded-Proto del proxy (ver SECURE_PROXY_SSL_HEADER)
